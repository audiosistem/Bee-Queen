# -*- coding: utf-8 -*-
import re

_FINISHED = ('ended', 'canceled', 'cancelled')


def show_finished(status):
    return str(status or '').strip().lower() in _FINISHED


def _date_digits(value):
    return re.sub(r'[^0-9]', '', str(value or ''))


def has_air_date(premiered):
    if not premiered or str(premiered) in ('0', ''):
        return False
    return len(_date_digits(premiered)) >= 8


def date_has_passed(premiered, today):
    try:
        return int(_date_digits(premiered)) <= int(_date_digits(today))
    except Exception:
        return False


def episode_unaired(premiered, status, today):
    """A future date is unaired. A missing date is unaired only while the show is still running."""
    if has_air_date(premiered):
        return not date_has_passed(premiered, today)
    return not show_finished(status)


def season_unaired(season, premiered, status, today, last_episode=None, episode_count=None, aired_episodes=None):
    """A season is unaired when none of its episodes have aired."""
    if has_air_date(premiered) and date_has_passed(premiered, today):
        return False
    try:
        if aired_episodes not in (None, '') and int(aired_episodes) > 0:
            return False
    except Exception:
        pass
    last = last_episode if isinstance(last_episode, dict) else None
    if last:
        try:
            last_s = int(last.get('season_number') or 0)
            last_e = int(last.get('episode_number') or 0)
            season_i = int(season)
        except Exception:
            last_s = last_e = season_i = 0
        if last_s > season_i or (last_s == season_i and last_e >= 1):
            return False
    if has_air_date(premiered):
        return True
    try:
        count = int(episode_count or 0)
    except Exception:
        count = 0
    if show_finished(status):
        return count == 0
    return True
