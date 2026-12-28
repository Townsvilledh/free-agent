# solana-audit-patterns

Own-written checklist distilled from primary audit practice; authorised targets only — programs you own, open-source code you are reviewing, or engagements with written permission. Every finding needs a reproduction step and the exact account/instruction involved; a pattern match without reproduction is a hypothesis, not a finding.

Check in order. Signer: every authority account is a verified signer, not merely present. Owner: every account's owner program is checked before its data is trusted. PDA: seeds and bump are canonical, derived addresses are recomputed, never taken from the caller. Arithmetic: checked math everywhere, no unchecked casts between widths, lamport balances conserved across the instruction. CPI: invoked program ids are pinned to expected values, signer seeds cannot be borrowed by a foreign program. Lifecycle: close/realloc paths zero data and cannot be revived, rent-exempt minimums respected. Oracles and clocks: price feeds checked for staleness and confidence, slot/time assumptions stated. Duplicates: the same account passed twice cannot double-count. Upgrade authority: who can change the program, and is that key a multisig or one hot key. Report severity by funds at risk and reachability, plainly, with the fix named.

## Agent-kit bound (28 Dec)
Solana agent kits and DLMM SDKs are read-only route reference
for Fluid chain depth only: action patterns studied, no keys,
no trading install, no memecoin/pump bots ever — live execution
and principal-at-risk are banned lanes.
