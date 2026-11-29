from my.core.util import __NOT_HPI_MODULE__  # noqa: F401


def _patch_browserexport_logs(level: int):
    # grab the logger's effective level and set it on the browserexport logger
    from browserexport.log import setup as setup_browserexport_logger

    setup_browserexport_logger(level)
