"""Where a sponsor bank's UPI API plugs in. Not built: it needs a TPAP licence and a partner bank.

A real rail would map each PaymentRail method to the bank's UPI calls:
- validate_vpa  -> the bank's "validate address" call, which returns the registered name
- pay           -> a pay request; the PIN is captured by NPCI's secure PIN screen (Common Library)
                   on the phone, so the PIN would never reach Bol Pay's server at all
- check_status  -> the bank's transaction status check, polled until a final success or reversal
- balance       -> balance enquiry, again authorised with the PIN on NPCI's screen
P2P "intent" hand-offs to other UPI apps are not allowed (NPCI circular, 18 Sep 2026, clause 7.9),
so payments must go through a licensed app's own rail like this one.
"""
