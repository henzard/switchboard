"""A cloud agent's wake through a link (DESIGN.md §49.17): the routine wake, for an agent on any platform
whose run an https POST with a bearer key can start (Grok Bot's webhook trigger, a receiver of one's own).
The same waker, rules and stand-in endpoint as ``test_routine_wake.py``; no real endpoint is called."""

from __future__ import annotations

import logging

import pytest
from fakes.fire_endpoint import LINK, LINK_HOST, LINK_KEY, TOKEN, URL
from pg_suite import stored_text
from test_routine_wake import World, fire, world  # noqa: F401  (fixtures)

from switchboard import routine_wake as pure


def settings(w: World) -> list[tuple[str, str]]:
    return list(w.b.on_loop(w.b.state.store.settings_with_prefix, "wake_link:"))


def test_a_mention_posts_to_the_link_with_its_key_and_never_the_message(world: World) -> None:  # noqa: F811
    """One POST to the saved address, its key as a bearer, and a body naming the room, the agent and the
    message id. Fails if the message's text leaves, Anthropic's header goes to another host, or it fires
    twice for one message."""
    w = world
    r = w.save(LINK, LINK_KEY)
    assert r.status_code == 200, r.text
    assert r.json()["link"] == LINK_HOST
    mid = w.say("@helper the secret plan is swordfish")
    w.tick()
    w.tick()
    (f,) = w.fire.fires()
    assert f["path"] == "/automations/webhook/0b5c-standin"
    assert f["headers"]["host"].split(":")[0] == LINK_HOST
    assert f["headers"]["authorization"] == f"Bearer {LINK_KEY}"
    assert "anthropic-version" not in f["headers"]
    assert f["body"] == {
        "text": pure.fire_text("#build", "helper", mid),
        "room": "#build",
        "agent": "helper",
        "message_id": mid,
    }
    assert w.wake()["last"]["ok"] is True


def test_a_link_waits_for_the_run_to_pass_like_a_routine(world: World) -> None:  # noqa: F811
    """One run at a time holds for a link too. Fails if a second mention starts a second run."""
    w = world
    w.save(LINK, LINK_KEY)
    w.say("@helper first")
    w.tick()
    w.say("@helper second")
    w.tick()
    assert len(w.fire.fires()) == 1
    w.cloud.call("pass", room="#build")
    w.tick()
    assert len(w.fire.fires()) == 2


def test_the_key_and_the_address_are_never_shown_or_logged(
    world: World,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only the host is shown: the path can be as good as a password. Fails if the key or the path reaches a
    response, a log or an event."""
    w = world
    caplog.set_level(logging.DEBUG)
    saved = w.save(LINK, LINK_KEY)
    w.say("@helper go")
    w.tick()
    assert saved.status_code == 200 and len(w.fire.fires()) == 1
    seen = (
        saved.text + w.web.get("/api/agent-tokens").text + str(w.b.call("room.history", {"room": "#build"}))
    )
    seen += "".join(r.getMessage() for r in caplog.records)
    seen += str(w.b.on_loop(lambda: [dict(e) for e in w.b.state.store.con.execute("SELECT * FROM events")]))
    assert LINK_KEY not in seen and "0b5c-standin" not in seen


def test_a_refusal_is_not_blamed_on_anthropic(world: World) -> None:  # noqa: F811
    """A refusing link stops, in words that fit any platform. Fails if it says Anthropic, or fires again."""
    w = world
    w.save(LINK, LINK_KEY)
    w.fire.status = 403
    w.say("@helper go")
    w.tick()
    w.clock.advance(7200)
    w.tick()
    assert len(w.fire.fires()) == 1
    assert w.wake()["broken"] and "Anthropic" not in w.wake()["broken"]


def test_an_address_inside_the_network_is_refused(world: World) -> None:  # noqa: F811
    """A link whose host resolves to a private address is never called. Fails if a person could use a wake to
    reach what only the server can."""
    w = world
    w.b.on_loop(lambda: setattr(w.b.state.waker, "allow_private", False))
    w.save(LINK, LINK_KEY)
    w.say("@helper go")
    w.tick()
    assert w.fire.requests == []
    assert "may not reach" in w.wake()["broken"]


def test_no_secret_outlives_its_wake(world: World) -> None:  # noqa: F811
    """Remove, a save of a Claude routine over it, and revoking the token each delete the link and its key.
    Fails if any leaves them in the database."""
    w = world
    path = f"/api/agent-tokens/{w.tid}/agents/helper/wake"
    w.save(LINK, LINK_KEY)
    assert len(settings(w)) == 2
    assert w.web.delete(path, headers=w.b.write_headers()).json() == {"set": False}
    assert settings(w) == []
    w.save(LINK, LINK_KEY)
    assert w.save(URL, TOKEN).status_code == 200
    assert settings(w) == [] and "link" not in w.wake()
    w.save(LINK, LINK_KEY)
    assert w.web.post(f"/api/agent-tokens/{w.tid}/revoke", json={}, headers=w.b.write_headers()).is_success
    assert settings(w) == []
    assert LINK_KEY not in stored_text(w.b.state.paths.db)


def test_members_say_a_link_wakes_it(world: World) -> None:  # noqa: F811
    """Members is told it is a link, so it does not claim a routine's auto mode. Fails if the two can't be
    told apart."""
    w = world
    w.save(LINK, LINK_KEY)
    got = w.b.on_loop(lambda: list(w.b.state.waker._status.values()))
    assert [s.get("link") for s in got] == [True]
    w.save(URL, TOKEN)
    got = w.b.on_loop(lambda: list(w.b.state.waker._status.values()))
    assert ["link" in s for s in got] == [False]


@pytest.mark.parametrize(
    ("url", "key"),
    [
        (LINK.replace("https", "http"), LINK_KEY),
        (LINK.replace("https://", "https://me:pw@"), LINK_KEY),
        (LINK + "#frag", LINK_KEY),
        (LINK + "x" * 200, LINK_KEY),
        (LINK, "short"),
        (LINK, "has a space in it"),
        (LINK, "k" * 201),
        ("https://api.anthropic.com/v1/messages", LINK_KEY),
        ("https://API.anthropic.com/v1/messages", LINK_KEY),
    ],
)
def test_a_bad_link_is_refused(world: World, url: str, key: str) -> None:  # noqa: F811
    """Fails if an address or key that could not work, or another Anthropic address, is stored."""
    assert world.save(url, key).status_code == 400
    assert settings(world) == []


def test_removing_a_person_removes_their_links(world: World) -> None:  # noqa: F811
    """A removed person's links go with their tokens, and nobody else's do. Fails if a key stays behind, or
    another person's wake is lost."""
    w = world
    w.save(LINK, LINK_KEY)

    def go() -> list[str]:
        st = w.b.state.store
        bob = st.person_add("bob", b"b" * 16, "0" * 64, 60.0)
        row = st.agent_token_add(bob.id, "bob-chat", "h" * 64, cloud=True)
        assert st.routine_wake_set(row.id, "bot", bob.id, pure.LINK_ID, "n" * 32, (LINK, LINK_KEY))
        assert len(st.settings_with_prefix("wake_link:")) == 4
        st.person_remove(bob.id)
        return [k for k, _ in st.settings_with_prefix("wake_link:")]

    assert w.b.on_loop(go) == [f"wake_link:{w.tid}:helper:key", f"wake_link:{w.tid}:helper:url"]
