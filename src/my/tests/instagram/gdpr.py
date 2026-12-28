import json
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from my.core.cfg import tmp_config

if TYPE_CHECKING:
    from my.instagram.gdpr import Message


@pytest.fixture
def export(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / 'instagram-owner-2026-12-27-abc'

    class user_config:
        class instagram:
            class gdpr:
                export_path = str(tmp_path / 'instagram-*')

    with tmp_config(modules='my.instagram.gdpr', config=user_config):
        yield root


def _write(path: Path, j: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # instagram exports have utf8 bytes escaped as if they were latin-1 characters
    mojibake = json.dumps(j, ensure_ascii=False).encode('utf8').decode('latin-1')
    path.write_text(json.dumps(json.loads(mojibake)))


def _profile(root: Path) -> None:
    _write(
        root / 'personal_information' / 'personal_information' / 'personal_information.json',
        {'profile_user': [{'string_map_data': {'Username': {'value': 'owner'}, 'Name': {'value': 'Owner Name'}}}]},
    )


def _thread(root: Path, dirname: str, *, title: str, participants: list[str], messages: list[dict]) -> None:
    _write(
        root / 'your_instagram_activity' / 'messages' / 'inbox' / dirname / 'message_1.json',
        {'title': title, 'participants': [{'name': p} for p in participants], 'messages': list(reversed(messages))},
    )


def _messages() -> list['Message']:
    from my.instagram.gdpr import messages

    res = []
    for m in messages():
        if isinstance(m, Exception):
            raise m
        res.append(m)
    return res


def test_group_senders(export: Path) -> None:
    _profile(export)
    _thread(
        export,
        'friends_123',
        title='Friends',
        participants=['Owner Name', 'Alex Example', 'Bella Fictional'],
        messages=[
            {'sender_name': 'Alex Example', 'timestamp_ms': 1_000, 'content': 'hi'},
            {'sender_name': 'Bella Fictional', 'timestamp_ms': 2_000, 'content': 'привет'},
            {'sender_name': 'Owner Name', 'timestamp_ms': 3_000, 'content': 'hey'},
        ],
    )
    res = [(m.user.full_name, m.text, m.thread_id) for m in _messages()]
    assert res == [
        ('Alex Example', 'hi', '123'),
        ('Bella Fictional', 'привет', '123'),
        ('Owner Name', 'hey', '123'),
    ]


def test_private_and_deleted_user_thread(export: Path) -> None:
    _profile(export)
    _thread(
        export,
        'alex_456',
        title='Alex Example',
        participants=['Alex Example', 'Owner Name'],
        messages=[
            {'sender_name': 'Alex Example', 'timestamp_ms': 1_000, 'content': 'one'},
            {'sender_name': 'Owner Name', 'timestamp_ms': 2_000, 'content': 'two'},
        ],
    )
    # deleted accounts: directory is just the numeric thread id
    _thread(
        export,
        '789',
        title='Instagram User',
        participants=['Instagram User', 'Owner Name'],
        messages=[{'sender_name': 'Instagram User', 'timestamp_ms': 3_000, 'content': 'three'}],
    )
    res = sorted((m.thread_id, m.user.username, m.text) for m in _messages())
    assert res == [
        ('456', 'alex', 'one'),
        ('456', 'owner', 'two'),
        ('789', 'instagramuser', 'three'),
    ]


def test_share_with_swapped_title(export: Path) -> None:
    _profile(export)
    _thread(
        export,
        'alex_456',
        title='Alex Example',
        participants=['Alex Example', 'Owner Name'],
        messages=[
            {
                'sender_name': 'Owner Name',
                'timestamp_ms': 1_000,
                'share': {'link': 'Альбом «Any Other City»', 'share_text': 'https://music.example.com/album/1'},
            },
        ],
    )
    [m] = _messages()
    assert 'Альбом «Any Other City»' in m.text
