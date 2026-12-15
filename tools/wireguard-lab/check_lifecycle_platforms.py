"""Native 0.12.15 x86 portability controls; no models or public traffic."""
import asyncio,hashlib,importlib.metadata,json,pathlib,sys
from types import SimpleNamespace
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"deploy/pureline-wireguard-20261128"),str(ROOT/"tools/wireguard-lab")]
import wireguard_lifecycle as lifecycle
import mitmproxy_rs
from probe_native_stream_close import probe

async def main():
    output=pathlib.Path(sys.argv[1])
    assert not output.exists()
    checks=[]
    checks.append({"name":"real-qualified-x86-library","passed":lifecycle.verify_lifecycle_sources()})
    with patch.object(lifecycle.platform,"machine",return_value="aarch64"):
        checks.append({"name":"x86-binary-rejected-under-arm-key","passed":not lifecycle.verify_lifecycle_sources()})
    with patch.object(lifecycle.platform,"system",return_value="unqualified"):
        checks.append({"name":"unknown-platform-rejected","passed":not lifecycle.verify_lifecycle_sources()})
    real_version=importlib.metadata.version
    with patch.object(lifecycle.importlib.metadata,"version",side_effect=lambda name:"0.12.16" if name=="mitmproxy_rs" else real_version(name)):
        checks.append({"name":"unqualified-version-rejected","passed":not lifecycle.verify_lifecycle_sources()})
    mechanism={"servers_created":0,"public_datagrams_sent":0,"native_callbacks":0}
    await probe(mechanism)
    checks.append({"name":"native-stream-ordering-real-datagram","passed":mechanism["passed"]})
    async def receive(stream): stream.close()
    private=mitmproxy_rs.wireguard.genkey()
    client_public=mitmproxy_rs.wireguard.pubkey(mitmproxy_rs.wireguard.genkey())
    server=await mitmproxy_rs.wireguard.start_wireguard_server("127.0.0.1",0,private,[client_public],receive,receive)
    del private,client_public
    manager=SimpleNamespace(servers=[SimpleNamespace(_servers=[server],mode=object())],connections={})
    terminal=await lifecycle.close_proxy_transports(manager)
    checks.append({"name":"product-shutdown-real-wireguard-server","passed":terminal["success"] and terminal["native_server_joins_completed"]==1})
    result={"checks":checks,"passed":all(c["passed"] for c in checks),"native_stream_probe":mechanism,"wireguard_shutdown":terminal,
            "native_version":real_version("mitmproxy_rs"),"native_binary_sha256":hashlib.sha256((pathlib.Path(mitmproxy_rs.__file__).parent/"mitmproxy_rs.abi3.so").read_bytes()).hexdigest(),
            "models_loaded":0,"public_requests":0}
    output.write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
    if not result["passed"]:raise SystemExit(1)
asyncio.run(main())
