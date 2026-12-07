"""A new take must not inherit another take's application or switch its Space."""
from types import SimpleNamespace

import pytest
from thundertalk.core import text_output as output


def app(name, pid):
    return SimpleNamespace(localizedName=lambda: name, processIdentifier=lambda: pid)


def test_focused_application_wins_over_stale_workspace(monkeypatch):
    chrome = app('Google Chrome', 20)
    code = app('Code', 10)
    monkeypatch.setattr(output, '_SYSTEM', 'Darwin')
    monkeypatch.setattr(output, '_previous_app', 'Code')
    monkeypatch.setattr(output, '_previous_app_pid', 10)
    monkeypatch.setattr(output, '_focused_application_pid', lambda: 20)
    monkeypatch.setattr(output, 'NSRunningApplication', SimpleNamespace(
        runningApplicationWithProcessIdentifier_=lambda pid: chrome if pid == 20 else None), raising=False)
    monkeypatch.setattr(output, 'NSWorkspace', SimpleNamespace(
        sharedWorkspace=lambda: SimpleNamespace(frontmostApplication=lambda: code)), raising=False)
    assert output.save_frontmost_app() == output.PasteTarget('Google Chrome', 20)
    assert output._get_frontmost_app() == 'Google Chrome'
    assert output._frontmost_pid() == 20


@pytest.mark.parametrize('front', [None, app('ThunderTalk', 99)])
def test_unavailable_or_self_target_does_not_reuse_previous_take(monkeypatch, front):
    monkeypatch.setattr(output, '_SYSTEM', 'Darwin')
    monkeypatch.setattr(output, '_previous_app', 'Code')
    monkeypatch.setattr(output, '_previous_app_pid', 10)
    monkeypatch.setattr(output, '_frontmost_application', lambda: front)
    assert output.save_frontmost_app() == output.PasteTarget()
    assert output.saved_target() == output.PasteTarget()


@pytest.fixture
def paste(monkeypatch):
    calls = []
    monkeypatch.setattr(output, '_SYSTEM', 'Darwin')
    monkeypatch.setattr(output.time, 'sleep', lambda _: None)
    monkeypatch.setattr(output, '_activate_previous_app', lambda: pytest.fail('must not change Space'))
    monkeypatch.setattr(output, '_save_clipboard', lambda: 'original')
    monkeypatch.setattr(output, '_restore_clipboard', lambda old: calls.append(('restore', old)))
    monkeypatch.setattr(output, '_clipboard_write_verified', lambda text, **kw: calls.append('write') or True)
    monkeypatch.setattr(output, '_send_cmd_v_darwin', lambda: calls.append('paste'))
    return calls


def test_stale_target_neither_activates_old_app_nor_touches_clipboard(monkeypatch, paste):
    monkeypatch.setattr(output, '_frontmost_pid', lambda: 20)
    assert not output._do_paste('synthetic', True, target=output.PasteTarget('Code', 10), require_focus=True)
    assert paste == []


def test_matching_target_pastes_without_application_activation(monkeypatch, paste):
    monkeypatch.setattr(output, '_frontmost_pid', lambda: 20)
    assert output._do_paste('synthetic', True, target=output.PasteTarget('Chrome', 20), require_focus=True)
    assert paste == ['write', 'paste', ('restore', 'original')]


def test_focus_change_while_preparing_clipboard_cancels_key_and_restores(monkeypatch, paste):
    pids = iter([20, 10])
    monkeypatch.setattr(output, '_frontmost_pid', lambda: next(pids))
    assert not output._do_paste('synthetic', True, target=output.PasteTarget('Chrome', 20), require_focus=True)
    assert paste == ['write', ('restore', 'original')]


def test_queued_paste_keeps_its_own_take_target(monkeypatch):
    workers, calls = [], []
    class Worker:
        def __init__(self, *, target, daemon):
            self.target = target
            workers.append(self)
        def start(self): pass
    monkeypatch.setattr(output.threading, 'Thread', Worker)
    monkeypatch.setattr(output, '_previous_app', 'Chrome')
    monkeypatch.setattr(output, '_previous_app_pid', 20)
    monkeypatch.setattr(output, '_do_paste', lambda text, keep, **kw: calls.append(kw['target']) or True)
    ticket = output.paste_dictation('synthetic')
    monkeypatch.setattr(output, '_previous_app', 'Code')
    monkeypatch.setattr(output, '_previous_app_pid', 10)
    workers[0].target()
    assert calls == [output.PasteTarget('Chrome', 20)]
    assert ticket.app == 'Chrome' and ticket.pid == 20 and ticket.ready.is_set()
