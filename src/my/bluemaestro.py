"""
[[https://bluemaestro.com/products/product-details/bluetooth-environmental-monitor-and-logger][Bluemaestro]] temperature/humidity/pressure monitor

Comptatible with Android apps:
- https://play.google.com/store/apps/details?id=com.bluemaestro.bmLogger
- https://play.google.com/store/apps/details?id=com.bluemaestro.tempo_plus_2 (older app)
- com.bluemaestro.tempo_utility (even older app, not even on google play anymore)
"""

from __future__ import annotations

import calendar
import sqlite3

# todo most of it belongs to DAL... but considering so few people use it I didn't bother for now
from abc import abstractmethod
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from kloggy.progress import progress

from my.core import (
    Paths,
    Res,
    Stats,
    get_files,
    make_logger,
    stat,
    unwrap,
)
from my.core.cachew import mcachew
from my.core.pandas import DataFrameT, as_dataframe
from my.core.sqlite import SqliteTool, sqlite_connection


class config(Protocol):
    @property
    @abstractmethod
    def export_path(self) -> Paths:
        raise NotImplementedError

    @property
    def tz(self) -> ZoneInfo:
        # fixme: later, rely on the timezone provider
        # NOTE: the timezone should be set with respect to the export date!!!
        # TODO: also need to mind the fold? maybe check a database that went past the DST change?
        return ZoneInfo('Europe/London')


def make_config() -> config:
    from my.config import bluemaestro as user_config

    class combined_config(user_config, config): ...

    return combined_config()


logger = make_logger(__name__)


def inputs() -> Sequence[Path]:
    cfg = make_config()
    return get_files(cfg.export_path)


Celsius = float
Percent = float
mBar = float


@dataclass
class Measurement:
    dt: datetime  # todo aware/naive
    temp: Celsius
    humidity: Percent
    pressure: mBar
    dewpoint: Celsius


# tolerated difference between the download time and the newest reading, e.g. due to clock skew
_DOWNLOAD_TOLERANCE_MS = 5 * 60 * 1000


def _inconsistent_timestamps(db: sqlite3.Connection, table: str, *, table_names: set[str]) -> str | None:
    '''
    Returns the reason if timestamps in the log table can't be right, otherwise None.

    For devices without a clock, the app assigns evenly spaced timestamps to the readings.
    It counts back from the download time, or forward from calcReferenceUnix if it's set in the settings.
    So the newest reading should be within one logging interval of the download.

    When this goes wrong, the whole table is mislabelled, e.g.:
    - with calcReferenceUnix set, the app keeps counting forward from it after the device memory wraps around,
      so the readings get shifted by days or months, or even dated after the download
    - some tables ended up dated years in the past
    '''
    (_device_id, export_ts, _log) = table.split('_')
    download_ms = int(export_ts)

    [(count, newest_ms)] = db.execute(f'SELECT count(*), max(unix) FROM {table}')
    if count == 0:
        return None
    if newest_ms > download_ms + _DOWNLOAD_TOLERANCE_MS:
        return 'readings dated after the download'

    meta = table.replace('_log', '_meta')
    if meta not in table_names:
        return None
    [(interval_s,)] = db.execute(f'SELECT interval FROM {meta}')
    interval_ms = interval_s * 1000
    if download_ms - newest_ms <= interval_ms + _DOWNLOAD_TOLERANCE_MS:
        return None

    # Devices with their own clock may legitimately stop logging a while before the download.
    # Their readings aren't evenly spaced, so only flag tables where the app computed the timestamps.
    # This check sorts the whole table, so it only runs for suspicious tables.
    [(uneven,)] = db.execute(
        f'SELECT count(*) FROM (SELECT unix - lag(unix) OVER (ORDER BY unix) AS step FROM {table}) WHERE step != ?',
        (interval_ms,),
    )
    if uneven > 0:
        return None
    return 'newest reading is more than one logging interval before the download'


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _earliest_unix_ms(dt: datetime) -> int:
    '''
    Returns the earliest unix timestamp in milliseconds that dt's wall time can stand for.

    Aware datetimes with the same tzinfo compare by wall time and ignore fold.
    So if dt's wall time is repeated or skipped by a DST change, a reading from before dt can still compare as newer than dt.
    '''
    return min((d - _EPOCH) // timedelta(milliseconds=1) for d in (dt.replace(fold=0), dt.replace(fold=1)))


@mcachew(depends_on=inputs)
def measurements() -> Iterable[Res[Measurement]]:
    cfg = make_config()
    tz = cfg.tz

    # todo ideally this would be via arguments... but needs to be lazy
    paths = inputs()
    last: datetime | None = None

    # tables are immutable, so can save on processing..
    processed_tables: set[str] = set()
    # FIXME really need to be more defensive here...
    # it's fine to have missing data somewhere in the midddle
    for path in progress(paths, logger=logger, unit='files'):
        tot = 0
        new = 0
        # todo assert increasing timestamp?
        with sqlite_connection(path, immutable=True, _via_apsw=True) as db:
            tool = SqliteTool(db)
            table_names = set(tool.get_table_names())
            old_format = 'data' in table_names

            db_dt: datetime | None = None
            if old_format:
                [(db_dts,)] = db.execute('SELECT last_download FROM info')
                if db_dts == 'N/A':
                    # ??? happens for 20180923-20180928
                    continue
                if db_dts.endswith(':'):
                    db_dts += '00'  # wtf.. happens on some day
                db_dt = datetime.strptime(db_dts, '%Y-%m-%d %H:%M:%S').replace(tzinfo=tz)
                log_tables = ['data']
            else:
                # Right, this looks really bad.
                # The device doesn't have internal time & what it does is:
                # 1. every X seconds, record a datapoint, store it in the internal memory
                # 2. on sync, take the phone's datetime ('now') and then ASSIGN the timestamps to the collected data
                #    as now, now - X, now - 2X, etc
                #
                # that basically means that for example, hourly timestamps are completely useless? because their error is about 1h
                # yep, confirmed on some historic exports. seriously, what the fuck???
                #
                # The device _does_ have an internal clock, but it's basically set to 0 every time you update settings
                # So, e.g. if, say, at 17:15 you set the interval to 3600, the 'real' timestamps would be
                # 17:15, 18:15, 19:15, etc
                # But depending on when you export, you might get
                # 17:35, 18:35, 19:35; or 17:55, 18:55, 19:55, etc
                # basically all you guaranteed is that the 'correct' interval is within the frequency
                # it doesn't seem to keep the reference time in the database
                #
                # UPD: fucking hell, so you can set the reference date in the settings (calcReferenceUnix field in meta db)
                # but it's not set by default.

                log_tables = [row[0] for row in db.execute('SELECT name FROM sqlite_sequence WHERE name LIKE "%_log"')]
                # 'omnibus' appears in bmLogger app, but seems that it contains the same data that last export contains?
                # not sure what's the point :shrug:
                log_tables = [t for t in log_tables if 'omnibus' not in t]
                log_tables = [t for t in log_tables if t not in processed_tables]
                # NOTE: seems like it's possble to get empty log_tables; had exports which genuinely had _info table but no corresponding _log
                processed_tables |= set(log_tables)

                consistent_tables = []
                for t in log_tables:
                    reason = _inconsistent_timestamps(db, t, table_names=table_names)
                    if reason is not None:
                        yield RuntimeError('inconsistent timestamps, skipping table', path, t, reason)
                        continue
                    consistent_tables.append(t)
                # Each table is queried and sorted on its own, which on the large exports is much faster than sorting all of them together.
                log_tables = sorted(consistent_tables)

                # todo use later?
                # TODO hmm the meta table was missing in 20260516134356/bmgateway.db file
                # _frequencies = [list(db.execute(f'SELECT interval from {t.replace("_log", "_meta")}'))[0][0] for t in log_tables]

                db_dt = None

            datapoints_per_db = 6000
            # ugh some time ago I only did it once in an hour.. in theory can detect from meta?
            lower = timedelta(days=datapoints_per_db / 24)
            upper = timedelta(days=10)  # kinda arbitrary

            for table in log_tables:
                if old_format:
                    datas = db.execute(
                        f'SELECT "{path.name}" as name, Time, Temperature, Humidity, Pressure, Dewpoint FROM data ORDER BY log_index'
                    )
                else:
                    # note: for some reason everything in the new table multiplied by 10
                    query = f'SELECT "{table}" AS name, unix, tempReadings / 10.0, humiReadings / 10.0, pressReadings / 10.0, dewpReadings / 10.0 FROM {table}'
                    params: tuple[int, ...] = ()
                    if last is not None:
                        # Rows that the `last` check below would drop are not read at all.
                        # So they skip the sanity checks too, and don't produce errors.
                        query += ' WHERE unix > ?'
                        params = (_earliest_unix_ms(last),)
                    datas = db.execute(f'{query} ORDER BY unix', params)

                for name, tsc, temp, hum, pres, dewp in datas:
                    # note: bluemaestro keeps local datetime
                    if old_format:
                        dt = _parse_old_format_datetime(tsc, tzinfo=tz)
                        assert db_dt is not None
                    else:
                        (_device_id, export_ts, _log) = name.split('_')
                        db_dt = datetime.fromtimestamp(int(export_ts) / 1000, tz=tz)
                        dt = datetime.fromtimestamp(tsc / 1000, tz=tz)

                    ## sanity checks (todo make defensive/configurable?)
                    # not sure how that happens.. but basically they'd better be excluded
                    if not (db_dt - lower <= dt <= db_dt + upper):
                        # todo could be more defenive??
                        yield RuntimeError('timestamp too far out', path, name, db_dt, dt)
                        continue

                    # err.. sometimes my values are just interleaved with these for no apparent reason???
                    if (temp, hum, pres, dewp) == (-144.1, 100.0, 1152.5, -144.1):
                        yield RuntimeError('the weird sensor bug', path, name, dt)
                        continue

                    assert -60 <= temp <= 60, (path, name, dt, temp)
                    ##

                    tot += 1
                    if last is not None and last >= dt:
                        continue
                    last = dt
                    new += 1
                    p = Measurement(
                        dt=dt,
                        temp=temp,
                        pressure=pres,
                        humidity=hum,
                        dewpoint=dewp,
                    )
                    yield p
        logger.debug(f'{path}: new {new}/{tot}')
    # logger.info('total items: %d', len(merged))
    # for k, v in merged.items():
    #     # TODO shit. quite a few of them have varying values... how is that freaking possible????
    #     # most of them are within 0.5 degree though... so just ignore?
    #     if isinstance(v, set) and len(v) > 1:
    #         print(k, v)
    # for k, v in merged.items():
    #     yield Point(dt=k, temp=v) # meh?


_MONTH_ABBRS = tuple(calendar.month_abbr)


def _parse_old_format_datetime(dts: str, *, tzinfo: ZoneInfo) -> datetime:
    """
    Parses date like 2018-Jul-15 02:57
    This is much faster than datetime.strptime(..., '%Y-%b-%d %H:%M')
    """
    date_s, time_s = dts.split(' ')
    (year_s, month_abbr, day_s) = date_s.split('-')
    hh_s, mm_s = time_s.split(':')

    # ugh, not sure what happened there? but some databased contain these
    if month_abbr == 'Juli':
        month_abbr = 'Jul'
    elif month_abbr == 'Aug.':
        month_abbr = 'Aug'

    month = _MONTH_ABBRS.index(month_abbr)

    return datetime(year=int(year_s), month=month, day=int(day_s), hour=int(hh_s), minute=int(mm_s), tzinfo=tzinfo)


def stats() -> Stats:
    return stat(measurements)


def dataframe() -> DataFrameT:
    """
    %matplotlib gtk
    from my.bluemaestro import dataframe
    dataframe().plot()
    """
    df = as_dataframe(measurements(), schema=Measurement)
    # todo not sure how it would handle mixed timezones??
    # todo hmm, not sure about setting the index
    return df.set_index('dt')


def fill_influxdb() -> None:
    from my.core import influxdb

    influxdb.fill(measurements(), measurement=__name__)


def check() -> None:
    temps = list(measurements())
    latest = temps[:-2]

    prev = unwrap(latest[-2]).dt
    last = unwrap(latest[-1]).dt

    # todo stat should expose a dataclass?
    # TODO ugh. might need to warn about points past 'now'??
    # the default shouldn't allow points in the future...
    #
    # TODO also needs to be filtered out on processing, should be rejected on the basis of export date?

    POINTS_STORED = 6000  # on device?
    FREQ_SEC = 60
    HOURS_STORED = POINTS_STORED / (60 * 60 / FREQ_SEC)  # around 4 days
    NOW = datetime.now()
    assert NOW - last < timedelta(hours=HOURS_STORED / 2), f'old backup! {last}'

    assert last - prev < timedelta(minutes=3), f'bad interval! {last - prev}'
