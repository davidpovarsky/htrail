"""Real WireGuard negative TLS, health and raw-datagram coverage controls."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from run_protocol_matrix import ready, terminate, curl_case


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--runtime",required=True)
    parser.add_argument("--receipt",required=True)
    args=parser.parse_args()
    runtime=Path(args.runtime);repo=Path(__file__).resolve().parents[2]
    result={"schema":1,"inference":False,"scope":"isolated real WireGuard direct loopback UDP negative controls",
            "started_utc":datetime.now(timezone.utc).isoformat(),"controls":{}}
    ca=runtime/"ca/mitmproxy-ca-cert.pem"
    server=client=None
    echo=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);echo.bind(("127.0.0.1",18645));echo.settimeout(.2)
    echo_count=[0];stop=threading.Event()
    def echo_loop():
        while not stop.is_set():
            try:
                data,addr=echo.recvfrom(2048);echo_count[0]+=1;echo.sendto(data,addr)
            except socket.timeout:pass
            except OSError:return
    thread=threading.Thread(target=echo_loop);thread.start()
    def start_server(policy, label):
        telemetry=runtime/(label+"-transport.json")
        env=dict(os.environ,PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(telemetry),PYTHONDONTWRITEBYTECODE="1")
        cmd=["/srv/pureline-poc/.venv/bin/mitmdump","--mode","wireguard:%s@127.0.0.1:18621"%(runtime/"wireguard.json"),
             "--mode","regular@127.0.0.1:18622","--set","confdir="+str(runtime/"ca"),"--set","flow_detail=0",
             "--set","ssl_insecure=false","--set","connection_strategy=lazy","-q",
             "-s",str(repo/"deploy/pureline-wireguard-20261128/transport_diagnostics_v3.py")]
        if policy:cmd += ["-s",str(repo/"deploy/pureline-wireguard-20261128/network_policy.py"),
                          "-s",str(repo/"deploy/pureline-wireguard-20261128/pureline_health.py")]
        proc=subprocess.Popen(cmd,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ready(18622,proc);return proc,telemetry
    def start_client(target):
        proc=subprocess.Popen([str(runtime/"protocol-client"),"--config",str(runtime/"client.json"),
            "--listen","127.0.0.1:18620","--udp-listen","127.0.0.1:18643","--udp-target",target],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ready(18620,proc);return proc
    try:
        for policy in [False,True]:
            label="raw_udp_policy" if policy else "raw_udp_baseline"
            server,telemetry=start_server(policy,label)
            client=start_client("127.0.0.1:18645")
            before=echo_count[0]
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as packet:
                packet.settimeout(1.2)
                packet.sendto(b"Pureline public raw UDP canary",("127.0.0.1",18643))
                try:received,_=packet.recvfrom(2048)
                except socket.timeout:received=None
            control={"origin_datagrams":echo_count[0]-before,"uninspected_echo_returned":received==b"Pureline public raw UDP canary"}
            result["controls"][label]=control
            terminate(client);client=None;terminate(server);server=None
            control["diagnostics"]=json.loads(telemetry.read_text())
        server,telemetry=start_server(True,"tls_security")
        client=start_client("example.com:443")
        proxy="http://127.0.0.1:18620"
        result["controls"]["trusted_tcp"]=curl_case("https://example.com/","h2",ca,proxy,repeats=1)
        result["controls"]["untrusted_client_ca"]=curl_case("https://example.com/","h2","/etc/ssl/certs/ca-certificates.crt",proxy,repeats=1)
        pin=subprocess.run(["curl","--silent","--max-time","10","--proxy",proxy,"--cacert",str(ca),
            "--pinnedpubkey","sha256//AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=","--output","/dev/null",
            "https://example.com/"],capture_output=True,text=True,timeout=15)
        result["controls"]["deliberate_pin_mismatch"]={"curl_exit":pin.returncode,"expected_exit":90}
        for label,site in [("upstream_self_signed","self-signed.badssl.com"),("upstream_expired","expired.badssl.com"),
                           ("upstream_hostname_mismatch","wrong.host.badssl.com")]:
            result["controls"][label]=curl_case("https://"+site+"/","http1",ca,proxy,repeats=1)
        untrusted_h3=subprocess.run([sys.executable,str(repo/"tools/wireguard-lab/h3_probe.py"),"--port","18643",
            "--server-name","example.com","--ca","/etc/ssl/certs/ca-certificates.crt","--timeout","5"],
            capture_output=True,text=True,timeout=12)
        result["controls"]["untrusted_client_ca_quic"]=json.loads(untrusted_h3.stdout)
        terminate(client);client=None
        client=start_client("example.com:443")
        trusted_h3=subprocess.run([sys.executable,str(repo/"tools/wireguard-lab/h3_probe.py"),"--port","18643",
            "--server-name","example.com","--ca",str(ca),"--timeout","5"],capture_output=True,text=True,timeout=12)
        result["controls"]["trusted_client_quic"]=json.loads(trusted_h3.stdout)
        nonce="e"*32
        health=subprocess.run(["curl","--silent","--max-time","3","--proxy",proxy,
            "http://192.0.2.2/.well-known/pureline/health?nonce="+nonce],capture_output=True,text=True,timeout=5)
        body=json.loads(health.stdout)
        result["controls"]["health_without_filter"]={"schema":body.get("schema"),"ready":body.get("ready"),
            "nonce_matched":body.get("nonce")==nonce,"runtime_manifest_absent":body.get("runtime_manifest") is None,
            "coverage":body.get("coverage"),"bytes":len(health.stdout)}
        bad=subprocess.run(["curl","--silent","--max-time","3","--proxy",proxy,"--output","/dev/null",
            "-w","%{http_code}","http://192.0.2.2/.well-known/pureline/health?nonce=invalid"],capture_output=True,text=True,timeout=5)
        result["controls"]["health_invalid_nonce"]={"status":int(bad.stdout)}
        terminate(client);client=None;terminate(server);server=None
        result["tls_diagnostics"]=json.loads(telemetry.read_text())
        result["passed"]=(result["controls"]["raw_udp_baseline"]["origin_datagrams"]==1
            and not result["controls"]["raw_udp_policy"]["uninspected_echo_returned"]
            and result["controls"]["raw_udp_policy"]["origin_datagrams"]==0
            and result["controls"]["trusted_tcp"]["curl_exit"]==0
            and result["controls"]["untrusted_client_ca"]["curl_exit"]==60
            and result["controls"]["deliberate_pin_mismatch"]["curl_exit"]==90
            and not result["controls"]["untrusted_client_ca_quic"]["ok"]
            and result["controls"]["trusted_client_quic"]["ok"]
            and result["controls"]["health_without_filter"]["nonce_matched"]
            and not result["controls"]["health_without_filter"]["ready"]
            and result["controls"]["health_invalid_nonce"]["status"]==400
            and all(result["controls"][name]["requests"][0]["status"]==502 for name in
                    ["upstream_self_signed","upstream_expired","upstream_hostname_mismatch"]))
    except Exception as error:
        result["runner_error_class"]=type(error).__name__
        result["passed"]=False
        raise
    finally:
        terminate(client);terminate(server)
        stop.set();echo.close();thread.join(timeout=2)
        result["finished_utc"]=datetime.now(timezone.utc).isoformat()
        result["isolated_processes_stopped"]=all(p is None or p.poll() is not None for p in (client,server))
        Path(args.receipt).write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"receipt":args.receipt,"passed":result.get("passed"),"controls":len(result["controls"])}))


if __name__=="__main__":main()
