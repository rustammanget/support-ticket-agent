"""Print the recommendation for the 8 sample tickets. No API calls."""
import rules
import shopdb
from test_b2 import EXPECTED

shopdb.build()
for number, (issue, wants, *_) in EXPECTED.items():
    view = shopdb.TicketView(shopdb.ticket_id(number))
    d = rules.decide(issue, wants, view.orders()[0])
    print(f"{view.ticket} {d['priority']:<6} {d['action']:<22} {d['amount']:>6} "
          f"{d['approver'] or '-'}")
