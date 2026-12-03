// Isolated protocol probe: genuine WireGuard UDP with TCP/UDP consumers.
// No system route, trust store, production profile or firewall is modified.
package main

import (
	"context"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/netip"
	"os"
	"os/signal"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"golang.zx2c4.com/wireguard/conn"
	"golang.zx2c4.com/wireguard/device"
	"golang.zx2c4.com/wireguard/tun/netstack"
)

type configuration struct {
	PrivateKey string `json:"private_key"`
	PublicKey  string `json:"public_key"`
	Endpoint   string `json:"endpoint"`
	Address    string `json:"address"`
	DNS        string `json:"dns"`
	MTU        int    `json:"mtu"`
}
type counters struct {
	Requests atomic.Int64
	Errors   atomic.Int64
	Up       atomic.Int64
	Down     atomic.Int64
	UDPUp    atomic.Int64
	UDPDown  atomic.Int64
}

func keyHex(s string) (string, error) {
	b, e := base64.StdEncoding.DecodeString(s)
	if e != nil || len(b) != 32 {
		return "", errors.New("invalid key")
	}
	return hex.EncodeToString(b), nil
}
func loopback(s string) bool {
	h, _, e := net.SplitHostPort(s)
	return e == nil && net.ParseIP(h) != nil && net.ParseIP(h).IsLoopback()
}

// Each explicitly started UDP listener forwards a single test client only,
// to one fixed destination. The receiving peer cannot redirect the destination.
func forwardUDP(ctx context.Context, tnet *netstack.Net, listen, target string, stats *counters) error {
	if !loopback(listen) {
		return errors.New("loopback UDP listener required")
	}
	host, port, e := net.SplitHostPort(target)
	if e != nil {
		return errors.New("invalid UDP target")
	}
	resolved, e := tnet.LookupContextHost(ctx, host)
	if e != nil || len(resolved) == 0 {
		return errors.New("target DNS failed")
	}
	var remote *net.UDPAddr
	for _, ip := range resolved {
		if addr, err := netip.ParseAddr(ip); err == nil && addr.Is4() {
			remote, e = net.ResolveUDPAddr("udp4", net.JoinHostPort(ip, port))
			break
		}
	}
	if remote == nil || e != nil {
		return errors.New("IPv4 target required")
	}
	upstream, e := tnet.DialUDP(nil, remote)
	if e != nil {
		return errors.New("tunneled UDP socket failed")
	}
	localAddr, e := net.ResolveUDPAddr("udp", listen)
	if e != nil {
		upstream.Close()
		return e
	}
	local, e := net.ListenUDP("udp", localAddr)
	if e != nil {
		upstream.Close()
		return e
	}
	var mu sync.Mutex
	var peer *net.UDPAddr
	go func() { <-ctx.Done(); local.Close(); upstream.Close() }()
	go func() {
		defer upstream.Close()
		defer local.Close()
		buf := make([]byte, 65535)
		for {
			n, from, err := local.ReadFromUDP(buf)
			if err != nil {
				return
			}
			mu.Lock()
			if peer == nil {
				peer = from
			}
			allowed := peer.String() == from.String()
			mu.Unlock()
			if !allowed {
				continue
			}
			if _, err = upstream.Write(buf[:n]); err != nil {
				stats.Errors.Add(1)
				return
			}
			stats.UDPUp.Add(1)
		}
	}()
	go func() {
		defer upstream.Close()
		defer local.Close()
		buf := make([]byte, 65535)
		for {
			n, err := upstream.Read(buf)
			if err != nil {
				return
			}
			mu.Lock()
			p := peer
			mu.Unlock()
			if p != nil {
				if _, err = local.WriteToUDP(buf[:n], p); err != nil {
					return
				}
				stats.UDPDown.Add(1)
			}
		}
	}()
	return nil
}

func main() {
	configPath := flag.String("config", "", "private lab configuration")
	listen := flag.String("listen", "127.0.0.1:18620", "loopback HTTP proxy")
	udpListen := flag.String("udp-listen", "", "optional loopback single-client UDP forwarder")
	udpTarget := flag.String("udp-target", "", "fixed H3/DNS test destination")
	flag.Parse()
	if !loopback(*listen) {
		log.Fatal("loopback listener required")
	}
	raw, e := os.ReadFile(*configPath)
	if e != nil {
		log.Fatal("cannot read laboratory configuration")
	}
	var c configuration
	if json.Unmarshal(raw, &c) != nil {
		log.Fatal("invalid configuration")
	}
	private, e := keyHex(c.PrivateKey)
	if e != nil {
		log.Fatal(e)
	}
	public, e := keyHex(c.PublicKey)
	if e != nil {
		log.Fatal(e)
	}
	addr, e := netip.ParseAddr(c.Address)
	if e != nil {
		log.Fatal("invalid address")
	}
	dns, e := netip.ParseAddr(c.DNS)
	if e != nil {
		log.Fatal("invalid DNS")
	}
	if c.MTU < 1280 || c.MTU > 1500 {
		log.Fatal("invalid MTU")
	}
	tun, tnet, e := netstack.CreateNetTUN([]netip.Addr{addr}, []netip.Addr{dns}, c.MTU)
	if e != nil {
		log.Fatal("netstack failed")
	}
	dev := device.NewDevice(tun, conn.NewDefaultBind(), device.NewLogger(device.LogLevelSilent, ""))
	defer dev.Close()
	if dev.IpcSet(fmt.Sprintf("private_key=%s\npublic_key=%s\nallowed_ip=0.0.0.0/0\nendpoint=%s\npersistent_keepalive_interval=25\n", private, public, c.Endpoint)) != nil {
		log.Fatal("WireGuard configuration failed")
	}
	if dev.Up() != nil {
		log.Fatal("WireGuard startup failed")
	}
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer cancel()
	var stats counters
	if *udpListen != "" {
		if *udpTarget == "" {
			log.Fatal("UDP target required")
		}
		if e = forwardUDP(ctx, tnet, *udpListen, *udpTarget, &stats); e != nil {
			log.Fatal(e)
		}
	}
	tr := &http.Transport{Proxy: nil, DialContext: tnet.DialContext, DisableCompression: true, MaxIdleConns: 48, MaxIdleConnsPerHost: 12, IdleConnTimeout: 60 * time.Second, ResponseHeaderTimeout: 30 * time.Second}
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/__pureline_lab_health" && !r.URL.IsAbs() {
			runtime, _ := dev.IpcGet()
			safe := map[string]string{}
			for _, line := range strings.Split(runtime, "\n") {
				kv := strings.SplitN(line, "=", 2)
				if len(kv) == 2 && (kv[0] == "last_handshake_time_sec" || kv[0] == "rx_bytes" || kv[0] == "tx_bytes") {
					safe[kv[0]] = kv[1]
				}
			}
			w.Header().Set("Content-Type", "application/json")
			json.NewEncoder(w).Encode(map[string]any{"transport": "wireguard-go-netstack-direct-udp", "wireguard": safe, "requests": stats.Requests.Load(), "errors": stats.Errors.Load(), "bytes_up": stats.Up.Load(), "bytes_down": stats.Down.Load(), "udp_datagrams_up": stats.UDPUp.Load(), "udp_datagrams_down": stats.UDPDown.Load()})
			return
		}
		stats.Requests.Add(1)
		if r.Method == http.MethodConnect {
			_, port, err := net.SplitHostPort(r.Host)
			if err != nil || (port != "80" && port != "443") {
				http.Error(w, "unsupported destination", 400)
				return
			}
			dialCtx, done := context.WithTimeout(r.Context(), 20*time.Second)
			up, err := tnet.DialContext(dialCtx, "tcp", r.Host)
			done()
			if err != nil {
				stats.Errors.Add(1)
				http.Error(w, "tunnel connection unavailable", 502)
				return
			}
			hj, ok := w.(http.Hijacker)
			if !ok {
				up.Close()
				http.Error(w, "unsupported", 500)
				return
			}
			client, buffer, err := hj.Hijack()
			if err != nil {
				up.Close()
				return
			}
			defer client.Close()
			defer up.Close()
			buffer.WriteString("HTTP/1.1 200 Connection Established\r\n\r\n")
			if buffer.Flush() != nil {
				return
			}
			deadline := time.Now().Add(3 * time.Minute)
			client.SetDeadline(deadline)
			up.SetDeadline(deadline)
			finished := make(chan struct{}, 2)
			go func() { n, _ := io.Copy(up, buffer); stats.Up.Add(n); finished <- struct{}{} }()
			go func() { n, _ := io.Copy(client, up); stats.Down.Add(n); finished <- struct{}{} }()
			<-finished
			return
		}
		if !r.URL.IsAbs() || r.URL.Scheme != "http" || (r.URL.Port() != "" && r.URL.Port() != "80") {
			http.Error(w, "absolute HTTP required", 400)
			return
		}
		out := r.Clone(r.Context())
		out.RequestURI = ""
		out.Header.Del("Proxy-Authorization")
		out.Header.Del("Proxy-Connection")
		resp, err := tr.RoundTrip(out)
		if err != nil {
			stats.Errors.Add(1)
			http.Error(w, "tunnel unavailable", 502)
			return
		}
		defer resp.Body.Close()
		for k, v := range resp.Header {
			for _, value := range v {
				w.Header().Add(k, value)
			}
		}
		w.WriteHeader(resp.StatusCode)
		n, _ := io.Copy(w, resp.Body)
		stats.Down.Add(n)
	})
	server := &http.Server{Addr: *listen, Handler: handler, ReadHeaderTimeout: 10 * time.Second, IdleTimeout: 90 * time.Second, MaxHeaderBytes: 64 * 1024, ErrorLog: log.New(io.Discard, "", 0)}
	go func() {
		<-ctx.Done()
		c, done := context.WithTimeout(context.Background(), 3*time.Second)
		defer done()
		server.Shutdown(c)
	}()
	log.Print("Pureline isolated protocol probe ready")
	if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal("probe listener failed")
	}
}
