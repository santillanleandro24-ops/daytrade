"""Chequeo de cuenta Alpaca: reloj del mercado, equity y buying power. Solo lectura.

Uso: python check_alpaca.py          # paper (PA3YVWVSEVR7)
     python check_alpaca.py --live   # cuenta REAL (solo lectura; admite automatizacion)
"""
import requests

from alpaca_common import MODE, VIRTUAL_CAPITAL, headers, load_env, trading_equity, verify_account


def main():
    base = load_env()
    acct = verify_account(base)

    clock = requests.get(f"{base}/v2/clock", headers=headers(), timeout=10)
    clock.raise_for_status()
    clock = clock.json()

    print(f"Cuenta:        {acct['account_number']} (OK, {MODE})  status={acct.get('status')}")
    print(f"Mercado:       {'ABIERTO' if clock['is_open'] else 'CERRADO'}  (ahora {clock['timestamp']})")
    print(f"Prox. apertura: {clock['next_open']}")
    print(f"Prox. cierre:   {clock['next_close']}")
    print(f"Equity:        ${float(acct['equity']):,.2f}")
    print(f"Buying power:  ${float(acct['buying_power']):,.2f}")
    if VIRTUAL_CAPITAL is not None:
        cap = trading_equity(acct)
        print(f"Capital virtual: ${cap:,.2f}  (base ${VIRTUAL_CAPITAL:,.0f}, {(cap / VIRTUAL_CAPITAL - 1) * 100:+.2f}%)")


if __name__ == "__main__":
    main()
