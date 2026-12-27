#!/usr/bin/env python3
"""SlowSend devnet evidence run: success + rejection transactions.

Usage: PROGRAM_ID=<id> PAYER_KEYPAIR=<path> python3 devnet_test.py
Writes evidence.json next to this script's parent directory.
"""
import json, os, struct, sys, time, urllib.request
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.instruction import Instruction, AccountMeta
from solders.message import Message
from solders.transaction import Transaction
from solders.hash import Hash

RPC = "https://api.devnet.solana.com"
PROGRAM = Pubkey.from_string(os.environ["PROGRAM_ID"])
SYSTEM = Pubkey.from_string("11111111111111111111111111111111")
COOLDOWN = 30  # slots, ~12s on devnet
evidence = {"program_id": str(PROGRAM), "cluster": "devnet", "txs": []}

def rpc(method, params):
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(RPC, data=body,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # devnet RPC drops connections; retry
            last = e
            time.sleep(1 + attempt)
    raise last

def send(name, ix, payer, expect_fail=False):
    bh = rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["result"]["value"]["blockhash"]
    tx = Transaction([payer], Message([ix], payer.pubkey()), Hash.from_string(bh))
    import base64
    raw = base64.b64encode(bytes(tx)).decode()
    res = rpc("sendTransaction", [raw, {"encoding": "base64", "skipPreflight": expect_fail,
                                         "preflightCommitment": "confirmed"}])
    entry = {"step": name, "expect_fail": expect_fail}
    if "error" in res:
        entry["error"] = res["error"]
        print(name, "ERROR", res["error"])
        evidence["txs"].append(entry)
        return entry
    sig = res["result"]
    entry["signature"] = sig
    entry["explorer"] = f"https://explorer.solana.com/tx/{sig}?cluster=devnet"
    for _ in range(30):
        time.sleep(2)
        st = rpc("getTransaction", [sig, {"commitment": "confirmed",
                                          "maxSupportedTransactionVersion": 0}])
        if st.get("result"):
            meta = st["result"]["meta"]
            entry["slot"] = st["result"]["slot"]
            entry["err"] = meta["err"]
            entry["logs"] = meta.get("logMessages")
            break
    print(name, sig, "err=", entry.get("err"))
    evidence["txs"].append(entry)
    return entry

def ix(op, accounts, args=b""):
    return Instruction(PROGRAM, struct.pack("<I", op) + args, accounts)

def main():
    payer = Keypair.from_json(open(os.environ["PAYER_KEYPAIR"]).read())
    owner = payer.pubkey()
    recipient = Keypair().pubkey()
    evidence["owner"] = str(owner)
    evidence["recipient"] = str(recipient)
    vault, _ = Pubkey.find_program_address([b"vault", bytes(owner)], PROGRAM)
    contact, _ = Pubkey.find_program_address(
        [b"contact", bytes(owner), bytes(recipient)], PROGRAM)
    evidence["vault_pda"] = str(vault)
    evidence["contact_pda"] = str(contact)
    M = AccountMeta
    existing = rpc("getAccountInfo", [str(vault), {"commitment": "confirmed"}])
    if existing.get("result", {}).get("value"):
        print("init_vault skipped: vault PDA already exists")
        evidence["txs"].append({"step": "init_vault", "note": "vault PDA already initialized in an earlier run"})
    else:
        send("init_vault", ix(0, [M(owner, True, True), M(vault, False, True),
                                  M(SYSTEM, False, False)], struct.pack("<Q", COOLDOWN)), payer)
    send("deposit", ix(1, [M(owner, True, True), M(vault, False, True),
                           M(SYSTEM, False, False)], struct.pack("<Q", 50_000_000)), payer)
    send("add_contact", ix(2, [M(owner, True, True), M(vault, False, True),
                               M(recipient, False, False), M(contact, False, True),
                               M(SYSTEM, False, False)],
                          struct.pack("<QQ", 10_000_000, 25_000_000)), payer)
    # Rejection 1: confirm before cooling-off elapses
    send("confirm_contact_early_rejected", ix(3, [M(owner, True, False),
         M(vault, False, False), M(recipient, False, False),
         M(contact, False, True)]), payer, expect_fail=True)
    # Rejection 2: guarded_send to untrusted contact
    send("guarded_send_untrusted_rejected", ix(5, [M(owner, True, False),
         M(vault, False, True), M(recipient, False, True),
         M(contact, False, True)], struct.pack("<Q", 5_000_000)), payer, expect_fail=True)
    print(f"waiting for cooldown {COOLDOWN} slots...")
    time.sleep(25)
    send("confirm_contact", ix(3, [M(owner, True, False), M(vault, False, False),
         M(recipient, False, False), M(contact, False, True)]), payer)
    send("guarded_send", ix(5, [M(owner, True, False), M(vault, False, True),
         M(recipient, False, True), M(contact, False, True)],
         struct.pack("<Q", 5_000_000)), payer)
    # Rejection 3: over per-send cap
    send("guarded_send_over_cap_rejected", ix(5, [M(owner, True, False),
         M(vault, False, True), M(recipient, False, True),
         M(contact, False, True)], struct.pack("<Q", 20_000_000)), payer, expect_fail=True)
    send("set_flagged", ix(4, [M(owner, True, False), M(recipient, False, False),
         M(contact, False, True)], struct.pack("<?", True)), payer)
    # Rejection 4: send while flagged
    send("guarded_send_flagged_rejected", ix(5, [M(owner, True, False),
         M(vault, False, True), M(recipient, False, True),
         M(contact, False, True)], struct.pack("<Q", 1_000_000)), payer, expect_fail=True)
    send("withdraw", ix(6, [M(owner, True, True), M(vault, False, True)],
         struct.pack("<Q", 10_000_000)), payer)
    out = os.path.join(os.path.dirname(__file__), "..", "evidence.json")
    json.dump(evidence, open(out, "w"), indent=2)
    print("evidence written", out)

if __name__ == "__main__":
    main()
