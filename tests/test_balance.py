from stoic_overseer.deepseek import DeepSeekClient, format_balance


def _client_with_infos(infos):
    c = DeepSeekClient("sk-test")
    c._request = lambda method, path, payload=None, timeout=None: {"is_available": True, "balance_infos": infos}
    return c


def _info(currency, total):
    return {"currency": currency, "total_balance": total, "granted_balance": "0", "topped_up_balance": total}


def test_check_key_keeps_all_balances_and_prefers_nonzero():
    bal = _client_with_infos([_info("USD", "0.00"), _info("CNY", "3.29")]).check_key()
    assert len(bal["balances"]) == 2
    assert bal["currency"] == "CNY" and bal["balance"] == "3.29"
    assert format_balance(bal) == "3.29 CNY"


def test_format_balance_shows_nonzero_currency_only():
    assert format_balance({"balances": [_info("CNY", "3.29"), _info("USD", "0.00")]}) == "3.29 CNY"
    assert format_balance({"balances": [_info("CNY", "0.00"), _info("USD", "5.00")]}) == "5.00 USD"


def test_format_balance_shows_both_when_both_nonzero():
    assert format_balance({"balances": [_info("CNY", "1.20"), _info("USD", "2.50")]}) == "1.20 CNY, 2.50 USD"


def test_format_balance_all_zero_and_legacy_shape():
    assert format_balance({"balances": [_info("CNY", "0.00"), _info("USD", "0.00")]}) == "0.00 CNY, 0.00 USD"
    assert format_balance({"balance": "12.50", "currency": "USD"}) == "12.50 USD"
    assert format_balance({"balance": "—", "currency": ""}) == ""
