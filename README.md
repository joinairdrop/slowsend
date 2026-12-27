# SlowSend — a cooling-off vault against address-poisoning scams

Built for **Qora Developer Grant #001** with the [Qora language](https://qorasdk.dev)
(`main.qora` is the entire on-chain logic).

## Why

Address poisoning is one of the cheapest scams in crypto: an attacker sends a
dust transaction from a lookalike address, it lands in your history, and one
hurried copy-paste sends real money to a stranger. Wallets warn, but warnings
are dismissible in the same second the mistake happens.

SlowSend removes the hurry on-chain. Money for third parties sits in a
per-owner PDA vault, and paying a new person is deliberately a two-step,
time-delayed process — the same pattern banks use for new payees, enforced by
the program instead of a UI:

1. **Register** the payee (`add_contact`) with a per-send cap and a lifetime cap.
   The payee cannot receive anything yet.
2. **Cooling-off**: a slot-based delay chosen by the owner at vault creation
   (1 slot to ~1 day) must fully elapse.
3. **Confirm** (`confirm_contact`) in a separate, later transaction. Only then
   is the payee trusted.
4. **Pay** (`guarded_send`) — the only third-party payment path. It re-checks
   recipient identity, flag state, trust, cooling-off, both caps, and vault
   balance on every send.
5. **Emergency brake** (`set_flagged`): flagging blocks sends instantly,
   revokes trust, and restarts the cooling-off clock, so clearing a flag can
   never silently re-enable payments.

The owner can always `withdraw` back to themselves instantly — the guards slow
down payments to other people, never trap the owner.

## Instructions (7)

| Instruction | What it does |
| --- | --- |
| `init_vault(cooldown_slots)` | Create the owner's PDA vault, choose the cooling-off period |
| `deposit(amount)` | Fund the vault with SOL |
| `add_contact(per_send_cap, total_cap)` | Register a payee PDA; untrusted, cooling-off starts |
| `confirm_contact` | Second step after cooling-off; marks the payee trusted |
| `set_flagged(flagged)` | Emergency block/unblock; flagging revokes trust + restarts clock |
| `guarded_send(amount)` | Pay a trusted, unflagged payee inside both caps |
| `withdraw(amount)` | Owner takes their own SOL back, no delay |

State: `Vault` PDA (`["vault", owner]`) and one `Contact` PDA per payee
(`["contact", owner, recipient]`), so a payee can never be registered twice
and another owner's contact book is unreachable by construction. A pure
`fits_within_cap` helper carries a Qora source contract
(`requires`/`ensures`) for the cap arithmetic.

## Security notes

- Explicit account capabilities (`Signer`, `Mut<PDA<...>>`, `has_one: owner`)
  make the compiler generate ownership/signer/writable checks.
- Checked arithmetic everywhere; cap and balance checks run before any transfer.
- `guarded_send` binds the actual recipient account to the registered
  recipient — paying a lookalike address through a trusted contact fails with
  `RecipientMismatch`.
- No admin, no upgrade path in the program logic, no external calls.

## Build & deploy (Devnet)

Prerequisites: Rust stable (rustup), Qora CLI built from
[Qorasdk/Qora](https://github.com/Qorasdk/Qora), Solana platform tools.

```sh
cargo install --path crates/qora-cli --locked   # inside the Qora repo
qora check main.qora
qora build --release main.qora                  # emits SBF + IDL + manifest
qora deploy --network devnet main.qora
```

## Devnet evidence

Deployed and exercised on Solana Devnet on 2026-12-27. Full machine-readable
record in [`evidence.json`](evidence.json); reproduce with
`PROGRAM_ID=<id> PAYER_KEYPAIR=<keypair> python3 scripts/devnet_test.py`
(requires `solders`).

- Program ID: `2yxw81YwwbJAjuWmdiRWaGH1aBsPX6qM3Yn4ceN2nRTZ`
- Explorer: https://explorer.solana.com/address/2yxw81YwwbJAjuWmdiRWaGH1aBsPX6qM3Yn4ceN2nRTZ?cluster=devnet
- Vault PDA: `GwBHCYsxsKhBcWR92ktUe359utHHH77csxyKxB2gAdEi`
  (cooldown 30 slots for this evidence run)

| Step | Result | Transaction |
| --- | --- | --- |
| `init_vault` | ✅ | [5o3DyZ3G…](https://explorer.solana.com/tx/5o3DyZ3GSAi432QBB3ysCAXuzrQRX8n3oXivZBZzm9HQabvE2fe2RuhhpUg7mC56iwGzBDnPQciSf89uBGNjS36u?cluster=devnet) |
| `deposit` 0.05 SOL | ✅ | [gL1a2HDf…](https://explorer.solana.com/tx/gL1a2HDfqY69GLsge35Bhuy7y6JiZ8breTQF1g5sjunFiz7PHfsNfnGESSoLKxVvHzDdfdJdaa6CoMNYBA62sDt?cluster=devnet) |
| `add_contact` (cap 0.01 / 0.025 SOL) | ✅ | [5LXgpRg3…](https://explorer.solana.com/tx/5LXgpRg3f5Xnx1R5dyHnGW5Dv8F4EztuTn1DDjxzNRjd1Kyo2chnUbb8JT7U7iP7LzBm4yH7FwKw2SyJa619iUGo?cluster=devnet) |
| `confirm_contact` before cooling-off | ❌ `CoolingOff` (1028) | [5JNPPFq5…](https://explorer.solana.com/tx/5JNPPFq5NW34nhMk4QTy3crwn4FEq17ys87nHMkctydutGqkibMn9oGBuCCpwsXePbjb138HDrEYYbsaovyZcyGC?cluster=devnet) |
| `guarded_send` to untrusted contact | ❌ `NotTrusted` (1029) | [4EHfjKdy…](https://explorer.solana.com/tx/4EHfjKdyJPTXTXEwxUrtVUKiTcLFKzQqhTW84N9xXRB2ZVKVC6AAxH24RBpn4X8fT14z256mZAmtB8WD8WW6pVM4?cluster=devnet) |
| `confirm_contact` after cooling-off | ✅ | [4D7TcvNk…](https://explorer.solana.com/tx/4D7TcvNkVCdo2DW259dBuGam5AgftWawD6FsAKzt5Yc1ahNaiADgtUuVerVuG5ChjLk3NHkRvvKLT1EGuMHhW8P?cluster=devnet) |
| `guarded_send` 0.005 SOL | ✅ | [5DoLHFEw…](https://explorer.solana.com/tx/5DoLHFEwSDM1CTSput4fC2c2rdY6SWAaeoLcrKEJatDYmMMridscQPwho6tgbJw9xRaCNn8gneSdM3w37QjSzyar?cluster=devnet) |
| `guarded_send` 0.02 SOL over per-send cap | ❌ `CapExceeded` (1031) | [2m5mb3Nf…](https://explorer.solana.com/tx/2m5mb3Nfd1x8cBTXhqinmiABmPXeG6dK6fc5N1ZSUWCtBDFyQA89UtPxfi1Zdw4CdEkywCqzUJnno6HTGeeEWMqR?cluster=devnet) |
| `set_flagged(true)` | ✅ | [MhUt2YKJ…](https://explorer.solana.com/tx/MhUt2YKJrKGok7VMFNhwkU6DQG6ZtArjLB9pvdZwgxMK6grLH5ihAe2ozLMegBi1BquHJfXeRDZegWwzU54PxDy?cluster=devnet) |
| `guarded_send` while flagged | ❌ `Flagged` (1030) | [5iveF7uv…](https://explorer.solana.com/tx/5iveF7uvuJgtcU9qm1BTSeiguV5qTKrXcajtrycP4YyDZSMQJYTj6G69jsihLcFhbp56L4sRoA1NKZHVBjN6an3a?cluster=devnet) |
| `withdraw` 0.01 SOL (owner, instant) | ✅ | [2WPGt579…](https://explorer.solana.com/tx/2WPGt579bAnNZox8nPEpRvpeBB3J6N7MH7nLiExxVUULXYBA52wqLyewXbPLNctkL4r8fMcPKkSdxUSiPy9jUXXo?cluster=devnet) |

## License

MIT
