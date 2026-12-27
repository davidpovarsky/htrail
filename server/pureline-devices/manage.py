"""People, levels and join codes by hand.

python -B manage.py DATABASE add NAME LEVEL | code PERSON | level PERSON LEVEL | app PERSON APP block|open|clear | remove DEVICE | list
python -B manage.py DATABASE accounts ACCOUNTS_DB list | owner CUSTOMER|none | approve WAITING | move PERSON CUSTOMER | disable CUSTOMER | reopen CUSTOMER WAITING
"""
import sys

from registry import Refused, Registry


def main(path, action, *values):
    registry = Registry(path)
    if action == "accounts":
        from accounts import Accounts
        store, command, *args = values
        accounts = Accounts(store, registry)
        if command == "list":
            for row in accounts.listing():
                print(*row, sep="\t")
        elif command == "owner" and len(args) == 1:
            accounts.owner(None if args[0] == "none" else int(args[0]))
        elif command == "approve":
            print("customer", accounts.approve(int(args[0])))
        elif command == "move":
            accounts.move(*map(int, args))
        elif command == "disable":
            accounts.disable(int(args[0]))
        elif command == "reopen":
            accounts.reopen(*map(int, args))
        else:
            raise SystemExit(__doc__)
    elif action == "add":
        household = registry.read("SELECT id FROM customers WHERE account IS NULL ORDER BY id LIMIT 1")
        customer = household[0][0] if household else registry.add_customer()
        print("person", registry.add_person(customer, *values))
    elif action == "code":
        print(registry.make_code(int(values[0])), "(one device, 15 minutes)")
    elif action == "level":
        registry.set_level(int(values[0]), values[1])
    elif action == "leave":
        if len(values) != 2:
            raise SystemExit("manage.py DATABASE leave PERSON approval|free")
        person, leave = values
        registry.set_leave(int(person), leave)
    elif action == "app":
        person, app, choice = values
        registry.set_person_choice(int(person), app, None if choice == "clear" else choice)
    elif action == "remove":
        registry.remove_device(int(values[0]))  # refused at once by the proxy; its key goes within a minute
    elif action == "list":
        for row in registry.read("SELECT p.id,p.name,p.level,d.id,d.name,d.platform,d.address,p.leave FROM people p"
                                 " LEFT JOIN devices d ON d.person=p.id ORDER BY p.id,d.id"):
            print(*row, sep="\t")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    try:
        main(*sys.argv[1:])
    except Refused as error:
        raise SystemExit(f"refused: {error}")
