"""Kite login from the dashboard: the browser flow of scripts/kite_login.py, for a server.
A port of apps/kite_login_dashboard.py, sharing its one-time codes and wrong-password lockout.

Not in the navbar; open it at ``/kite-login`` and register that address as the app's redirect URL
on developers.kite.trade. Places no orders. Shows no tokens.
"""

import logging
import os
from urllib.parse import urlencode

from apps.kite_login_dashboard import (
    ADMIN_PASSWORD_ENV,
    USER_ID_ENV,
    _check_password,
    _locked_for,
    _masked,
    _mint_state,
    _take_state,
)
from market.providers import kite_session as ks
from utils.public_mode import is_public
from web.builder import Page

logger = logging.getLogger(__name__)

#: What Zerodha adds to the address when it sends the browser back here.
REDIRECT_PARAMS = ["request_token", "state", "status", "dest", "action", "type"]


def _status(p: Page, api_key: str) -> None:
    session = ks.load_session(api_key)
    if session:
        p.success(f"Kite session active for {_masked(session.user_id)}, "
                  f"{session.hours_left():.1f} h left (until 06:00 IST).")
    else:
        p.info("No valid Kite session. Kite tokens die at 06:00 IST every day.")


def _param(p: Page, name: str) -> str:
    value = p.params.get(name)
    return "" if value is None else str(value)


def _handle_redirect(p: Page, api_key: str, api_secret: str) -> None:
    request_token, state, status = _param(p, "request_token"), _param(p, "state"), _param(p, "status")
    p.clear_params = REDIRECT_PARAMS  # the token works once; don't leave it in the address bar

    if status and status.lower() != "success":
        p.error(f"Zerodha reported the login as {status!r}.")
        return
    if not _take_state(state):
        logger.warning("Kite login page: redirect with a missing, spent or expired state code")
        p.error("This login link is not valid or has expired. Unlock the page and start again.")
        return
    try:
        session = ks.exchange_request_token(api_key, api_secret, request_token)
    except ks.KiteAuthError as exc:
        p.error(str(exc))
        return

    expected_user = (os.getenv(USER_ID_ENV) or "").strip().upper()
    if expected_user and session.user_id.upper() != expected_user:
        ks.invalidate_session(api_key, session.access_token)
        logger.warning("Kite login page: refused a session for another Zerodha user")
        p.error("That Zerodha account is not the one this server is set up for. Nothing was saved.")
        return

    ks.save_session(session)
    logger.info("Kite login page: saved a session for %s", _masked(session.user_id))
    p.success(f"Logged in to Kite as {_masked(session.user_id)}. Kite pages can use it now.")


def _hand_to_local_script(p: Page) -> None:
    """A login started by scripts/kite_login.py on a laptop: show the address to paste there.

    Nothing is exchanged or saved here, and no password is needed: the request token is already
    in this visitor's own address bar, and it is useless without the API secret.
    """
    status = _param(p, "status")
    if status and status.lower() != "success":
        p.error(f"Zerodha reported the login as {status!r}.")
        return
    query = urlencode({"request_token": _param(p, "request_token"), "status": status or "success"})
    p.info("This login was started by scripts/kite_login.py. Copy the line below and paste it into "
           "the script. This server keeps nothing.")
    p.code(f"https://kite-login/?{query}")


def page_kite_login(p: Page) -> None:
    p.title("Kite login")
    api_key, api_secret = ks.api_key_from_env(), ks.api_secret_from_env()
    if not (api_key and api_secret):
        p.warning("Kite is not set up on this server (KITE_API_KEY and KITE_API_SECRET).")
        return
    if is_public() and not (os.getenv(ADMIN_PASSWORD_ENV) or "").strip():
        p.warning(f"Logging in from this page is disabled: {ADMIN_PASSWORD_ENV} is not set.")
        return

    if "request_token" in p.params and _param(p, "dest") == "local":
        _hand_to_local_script(p)
        return
    if "request_token" in p.params:
        _handle_redirect(p, api_key, api_secret)
    _status(p, api_key)

    if is_public() and not p.session.get("kite_admin_ok"):
        wait = _locked_for()
        if wait:
            p.error(f"Too many wrong passwords. Try again in {wait // 60 + 1} min.")
            return
        # Checked before the form is drawn, so a correct password replaces the form with the link.
        if p.action == "unlock" and _check_password(_param(p, "kite_admin_password")):
            p.session["kite_admin_ok"] = True
        else:
            with p.card():
                p.text_input("Admin password", key="kite_admin_password", password=True, lazy=True)
                p.button("Unlock", "unlock", primary=True)
            if p.action == "unlock":
                p.error("Wrong password.")
            return

    target = f"{ks.login_url(api_key)}&{urlencode({'redirect_params': urlencode({'state': _mint_state()})})}"
    p.link_button("Log in to Kite (Zerodha)", target, primary=True)
    p.caption("You log in on Zerodha's own page; this app never sees your password or TOTP. "
              "Zerodha sends you back here and the day's token is saved for every page. "
              "The link works once, for 10 minutes.")
