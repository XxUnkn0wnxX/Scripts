"""Keep PSN tests away from the real account, browser, network and rate-limit database."""

from unittest.mock import Mock

import pytest
import requests
from psnawp_api.core.request_builder import RequestBuilder

import psn_account_id as cli
import psn_session as store


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected network, browser or credential access")

    def init_transport(builder, *args, **kwargs):
        builder.session = requests.Session()
        builder.session.trust_env = False
        builder.limiter = Mock()

    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", unexpected)
    monkeypatch.setattr(RequestBuilder, "__init__", init_transport)
    monkeypatch.setattr(cli.webbrowser, "open", unexpected)
    monkeypatch.setattr(cli, "copy_link", Mock(return_value=False))
    monkeypatch.setattr("builtins.input", unexpected)
    monkeypatch.setattr(cli, "masked_input", unexpected)
