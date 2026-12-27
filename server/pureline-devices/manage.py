"""People, levels and join codes by hand, until there is a customer login.

python -B manage.py DATABASE add NAME LEVEL | code PERSON | level PERSON LEVEL | app PERSON APP block|open|clear | remove DEVICE | list
"""
import sys

from registry import Refused, Registry


def main(path, action, *values):
    registry = Registry(path)
    if action == "add":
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
