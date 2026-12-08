"""Reconcile official Gateway management metadata with the private inventory.
Administrative QA only: never returns category membership, network identifiers,
policy expressions, traffic rules, or a compatibility/allow verdict.
"""
import catalog
import re

MAX_ROWS=40000
ENDPOINTS=(
    ("configuration","gateway/configuration"),
    ("locations","gateway/locations"),
    ("rules","gateway/rules"),
    ("profiles","gateway/profiles"),
    ("registered_devices","devices/physical-devices?per_page=1&active_registrations=only"),
)

def reconcile(snapshot, body, selected):
    status=catalog.validate(snapshot)
    if not isinstance(body,dict) or body.get("success") is not True:
        raise ValueError("invalid Gateway response")
    rows=body.get("result")
    if not isinstance(rows,list) or not rows or len(rows)>MAX_ROWS:
        raise ValueError("invalid Gateway entries")
    inventory={x["id"]:x["name"] for x in snapshot["applications"]}
    apps={}
    types={}
    references=set()
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError("invalid Gateway row")
        entry=catalog.valid_row(row)
        identifier=entry["id"]
        type_id=row.get("application_type_id")
        if type_id is not None:
            if type(type_id) is not int or not 0<=type_id<=4294967295:
                raise ValueError("invalid category reference")
            if identifier in apps:raise ValueError("duplicate Gateway application")
            apps[identifier]=entry["name"]
            references.add(type_id)
        else:
            if identifier in types:raise ValueError("duplicate Gateway category")
            types[identifier]=entry["name"]
    missing=set(inventory)-set(apps)
    extra=set(apps)-set(inventory)
    mismatch={i for i in inventory.keys() & apps.keys() if inventory[i]!=apps[i]}
    unmatched_categories=references-types.keys()
    cases=[]
    for x in selected:
        row=catalog.valid_row(x)
        if inventory.get(row["id"])!=row["name"]:raise ValueError("case not in inventory")
        cases.append({"name":row["name"],"catalog_id_matches":apps.get(row["id"])==row["name"]})
    identity_complete=not (missing or extra or mismatch)
    return {"scope":"metadata identity comparison only; no traffic acceptance",
            "total_rows":len(rows),"application_rows":len(apps),"category_rows":len(types),
            "exact_id_and_name_matches":len(inventory)-len(missing)-len(mismatch),
            "missing_application_count":len(missing),"additional_application_count":len(extra),
            "name_mismatch_count":len(mismatch),"unresolved_category_reference_count":len(unmatched_categories),
            "inventory_fresh":status["fresh"],"identity_complete":identity_complete,
            "selected":cases}

def summarize_endpoint(name,status,body):
    if name not in {x[0] for x in ENDPOINTS}:raise ValueError("unknown endpoint")
    output={"http":status,"success":status==200 and isinstance(body,dict) and body.get("success") is True}
    if not output["success"]:return output
    result=body.get("result")
    if name=="configuration":
        if not isinstance(result,dict):raise ValueError("invalid configuration response")
        output["configuration_present"]=True
        return output
    if not isinstance(result,list) or len(result)>MAX_ROWS or any(not isinstance(x,dict) for x in result):
        raise ValueError("invalid collection response")
    info=body.get("result_info") or {}
    if not isinstance(info,dict):raise ValueError("invalid pagination metadata")
    cursors=info.get("cursors") or {}
    if not isinstance(cursors,dict):raise ValueError("invalid pagination cursors")
    total=info.get("total_count")
    has_more=bool(info.get("cursor") or cursors.get("after") or
                  (type(info.get("total_pages")) is int and info["total_pages"]>1) or
                  (type(total) is int and total>len(result)))
    output.update({"returned":len(result),"has_more":has_more})
    if type(total) is int and total>=len(result):output["total_count"]=total
    elif not has_more:output["total_count"]=len(result)
    if name=="rules":
        output["enabled_count_in_response"]=sum(x.get("enabled") is True for x in result)
    return output

def account_preflight(client, account):
    if not re.fullmatch(r"[a-f0-9]{32}",account):
        raise ValueError("invalid account id")
    result={}
    for name,path in ENDPOINTS:
        try:
            response=client.get("https://api.cloudflare.com/client/v4/accounts/"+account+"/"+path)
            result[name]=summarize_endpoint(name,response.status_code,response.json())
        except Exception as exc:
            result[name]={"success":False,"error":type(exc).__name__}
    return {"checks":result,"data_plane_verified":False,
            "scope":"account prerequisites only; no device, policy or route changes"}
