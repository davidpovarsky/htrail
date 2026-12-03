// Synthetic IP-family audit over genuine WireGuard; no system routes or fallback dialer.
package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"os"
	"strings"
	"time"

	"golang.zx2c4.com/wireguard/conn"
	"golang.zx2c4.com/wireguard/device"
	"golang.zx2c4.com/wireguard/tun/netstack"
)

type config struct {
	PrivateKey string `json:"private_key"`
	PublicKey  string `json:"public_key"`
	Endpoint   string `json:"endpoint"`
}
type result struct {
	Label       string `json:"label"`
	Success     bool   `json:"success"`
	Error       string `json:"error,omitempty"`
	DurationMS  int64  `json:"duration_ms"`
	Status      int    `json:"status,omitempty"`
	TLSVerified bool   `json:"tls_verified,omitempty"`
	Protocol    string `json:"protocol,omitempty"`
	IPv4        int    `json:"ipv4_answers,omitempty"`
	IPv6        int    `json:"ipv6_answers,omitempty"`
}

func classify(e error) string {
	if e == nil {
		return ""
	}
	s := strings.ToLower(e.Error())
	switch {
	case strings.Contains(s, "timeout") || strings.Contains(s, "deadline"):
		return "timeout"
	case strings.Contains(s, "no suitable address") || strings.Contains(s, "no route") || strings.Contains(s, "network is unreachable"):
		return "family_unavailable"
	case strings.Contains(s, "no such host"):
		return "no_dns_answer"
	case strings.Contains(s, "certificate"):
		return "certificate_validation"
	case strings.Contains(s, "refused"):
		return "connection_refused"
	default:
		return "transport_failure"
	}
}
func key(s string) string {
	b, e := base64.StdEncoding.DecodeString(s)
	if e != nil || len(b) != 32 {
		panic("invalid isolated key")
	}
	return hex.EncodeToString(b)
}
func main() {
	configPath := flag.String("config", "", "new isolated peer file")
	family := flag.String("family", "dual", "ipv4, ipv6 or dual inner interface")
	allowed6 := flag.Bool("allowed6", false, "include IPv6 only in this synthetic probe")
	caPath := flag.String("ca", "", "public synthetic CA")
	output := flag.String("output", "", "new receipt path")
	holdTraffic := flag.Int("hold-traffic-ms", 0, "bounded verified HTTP and DNS traffic during server stop")
	disconnectDrain := flag.Int("disconnect-drain-ms", 0, "bounded FIN flush while isolated WG device stays up")
	flag.Parse()
	if *disconnectDrain < 0 || *disconnectDrain > 2000 || *holdTraffic < 0 || *holdTraffic > 10000 {
		panic("bounded drain required")
	}
	if *family != "ipv4" && *family != "ipv6" && *family != "dual" {
		panic("invalid family")
	}
	raw, e := os.ReadFile(*configPath)
	if e != nil || len(raw) > 16384 {
		panic("isolated config unavailable")
	}
	var c config
	if json.Unmarshal(raw, &c) != nil {
		panic("invalid config")
	}
	endpoint, e := netip.ParseAddrPort(c.Endpoint)
	if e != nil || !endpoint.Addr().IsLoopback() {
		panic("loopback-only outer endpoint required")
	}
	var addresses []netip.Addr
	if *family != "ipv6" {
		addresses = append(addresses, netip.MustParseAddr("10.0.0.1"))
	}
	if *family != "ipv4" {
		addresses = append(addresses, netip.MustParseAddr("fd00:189::1"))
	}
	dns := netip.MustParseAddr("10.0.0.53")
	if *family == "ipv6" {
		dns = netip.MustParseAddr("fd00:189::53")
	}
	tun, tnet, e := netstack.CreateNetTUN(addresses, []netip.Addr{dns}, 1280)
	if e != nil {
		panic("netstack initialization")
	}
	dev := device.NewDevice(tun, conn.NewDefaultBind(), device.NewLogger(device.LogLevelSilent, ""))
	defer dev.Close()
	routes := "allowed_ip=0.0.0.0/0\n"
	if *allowed6 {
		routes += "allowed_ip=::/0\n"
	}
	if dev.IpcSet(fmt.Sprintf("private_key=%s\npublic_key=%s\n%sendpoint=%s\n", key(c.PrivateKey), key(c.PublicKey), routes, c.Endpoint)) != nil {
		panic("isolated peer rejected")
	}
	if dev.Up() != nil {
		panic("device startup")
	}
	roots := x509.NewCertPool()
	ca, e := os.ReadFile(*caPath)
	if e != nil || !roots.AppendCertsFromPEM(ca) {
		panic("public CA required")
	}
	transport := &http.Transport{Proxy: nil, DialContext: tnet.DialContext, TLSClientConfig: &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS12}, ForceAttemptHTTP2: true, ResponseHeaderTimeout: 1500 * time.Millisecond}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: 2500 * time.Millisecond}
	h1Transport := transport.Clone()
	h1Transport.ForceAttemptHTTP2 = false
	h1Transport.TLSNextProto = map[string]func(string, *tls.Conn) http.RoundTripper{}
	h1Transport.TLSClientConfig.NextProtos = []string{"http/1.1"}
	defer h1Transport.CloseIdleConnections()
	h1Client := &http.Client{Transport: h1Transport, Timeout: 2500 * time.Millisecond}
	rows := []result{}
	for _, test := range []struct{ label, url string }{{"http_ipv4_literal", "http://192.0.2.1/probe"}, {"http_ipv6_literal", "http://[2001:db8:189::1]/probe"}, {"https_ipv4_literal", "https://192.0.2.1/probe"}, {"https_ipv6_literal", "https://[2001:db8:189::1]/probe"}, {"https_ipv4_h1", "https://192.0.2.1/probe"}, {"https_dual_dns", "https://dual.pureline.invalid/probe"}, {"https_ipv6_only_dns", "https://v6.pureline.invalid/probe"}} {
		start := time.Now()
		r := result{Label: test.label}
		selectedClient := client
		if test.label == "https_ipv4_h1" {
			selectedClient = h1Client
		}
		resp, err := selectedClient.Get(test.url)
		if err == nil {
			body, readErr := io.ReadAll(io.LimitReader(resp.Body, 1025))
			resp.Body.Close()
			r.Status = resp.StatusCode
			r.Success = readErr == nil && resp.StatusCode == 200 && string(body) == "PURELINE_SYNTHETIC_NETWORK_OK"
			r.Protocol = resp.Proto
			if resp.TLS != nil {
				r.TLSVerified = len(resp.TLS.VerifiedChains) > 0
			}
			if !r.Success {
				r.Error = "unexpected_synthetic_response"
			}
		} else {
			r.Error = classify(err)
		}
		r.DurationMS = time.Since(start).Milliseconds()
		rows = append(rows, r)
	}
	// Negative control: ordinary chain verification must reject an unknown CA.
	invalidTransport := transport.Clone()
	invalidTransport.TLSClientConfig.RootCAs = x509.NewCertPool()
	invalidClient := &http.Client{Transport: invalidTransport, Timeout: 2500 * time.Millisecond}
	invalidURL := "https://192.0.2.1/probe"
	if *family == "ipv6" {
		invalidURL = "https://[2001:db8:189::1]/probe"
	}
	invalidStart := time.Now()
	invalidResponse, invalidError := invalidClient.Get(invalidURL)
	if invalidResponse != nil {
		invalidResponse.Body.Close()
	}
	invalidTransport.CloseIdleConnections()
	rows = append(rows, result{Label: "https_untrusted_ca_rejected", Success: invalidError != nil && classify(invalidError) == "certificate_validation", Error: classify(invalidError), DurationMS: time.Since(invalidStart).Milliseconds()})
	for _, name := range []string{"dual.pureline.invalid", "v6.pureline.invalid"} {
		start := time.Now()
		ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
		ips, err := tnet.LookupContextHost(ctx, name)
		cancel()
		r := result{Label: "dns_" + strings.Split(name, ".")[0], Success: err == nil, Error: classify(err), DurationMS: time.Since(start).Milliseconds()}
		for _, ip := range ips {
			a, err := netip.ParseAddr(ip)
			if err == nil {
				if a.Is4() {
					r.IPv4++
				} else {
					r.IPv6++
				}
			}
		}
		rows = append(rows, r)
	}
	for _, target := range []struct{ label, ip string }{{"raw_udp_ipv4", "192.0.2.2"}, {"raw_udp_ipv6", "2001:db8:189::2"}} {
		start := time.Now()
		r := result{Label: target.label}
		u, err := tnet.DialUDP(nil, &net.UDPAddr{IP: net.ParseIP(target.ip), Port: 18927})
		if err == nil {
			u.SetDeadline(time.Now().Add(900 * time.Millisecond))
			_, err = u.Write([]byte("PURELINE_SYNTHETIC_UDP"))
			if err == nil {
				buf := make([]byte, 128)
				n, x := u.Read(buf)
				err = x
				r.Success = x == nil && string(buf[:n]) == "PURELINE_SYNTHETIC_UDP"
			}
			u.Close()
		}
		r.Error = classify(err)
		r.DurationMS = time.Since(start).Milliseconds()
		rows = append(rows, r)
	}
	for _, target := range []struct{ label, address, network string }{{"raw_tcp_ipv4", "192.0.2.2:18928", "tcp4"}, {"raw_tcp_ipv6", "[2001:db8:189::2]:18928", "tcp6"}} {
		start := time.Now()
		r := result{Label: target.label}
		ctx, cancel := context.WithTimeout(context.Background(), 900*time.Millisecond)
		s, err := tnet.DialContext(ctx, target.network, target.address)
		cancel()
		if err == nil {
			s.SetDeadline(time.Now().Add(900 * time.Millisecond))
			_, err = s.Write([]byte("PURELINE_SYNTHETIC_TCP"))
			if err == nil {
				buf := make([]byte, 128)
				n, x := s.Read(buf)
				err = x
				r.Success = x == nil && string(buf[:n]) == "PURELINE_SYNTHETIC_TCP"
			}
			s.Close()
		}
		r.Error = classify(err)
		r.DurationMS = time.Since(start).Milliseconds()
		rows = append(rows, r)
	}
	h1Transport.CloseIdleConnections()
	transport.CloseIdleConnections()
	if *disconnectDrain > 0 {
		time.Sleep(time.Duration(*disconnectDrain) * time.Millisecond)
	}
	ipc, _ := dev.IpcGet()
	safe := map[string]string{}
	for _, line := range strings.Split(ipc, "\n") {
		v := strings.SplitN(line, "=", 2)
		if len(v) == 2 && (v[0] == "rx_bytes" || v[0] == "tx_bytes" || v[0] == "last_handshake_time_sec") {
			safe[v[0]] = v[1]
		}
	}
	receipt := map[string]any{"schema": 1, "scope": "Synthetic userspace inner-IP audit; not physical iOS containment or NAT64", "time": time.Now().UTC().Format(time.RFC3339Nano), "interface_family": *family, "peer_allows_ipv6": *allowed6, "outer_ipv6": endpoint.Addr().Is6(), "tls_verification_disabled": false, "host_fallback_dialer": false, "disconnect_drain_ms": *disconnectDrain, "hold_traffic_ms": *holdTraffic, "wireguard": safe, "results": rows}
	data, _ := json.MarshalIndent(receipt, "", "  ")
	f, err := os.OpenFile(*output, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		panic("new receipt path required")
	}
	f.Write(append(data, '\n'))
	f.Close()
	if *holdTraffic > 0 {
		began := time.Now()
		until := began.Add(time.Duration(*holdTraffic) * time.Millisecond)
		counts := map[string]int{"cycles": 0, "http_success": 0, "http_failure": 0, "dns_success": 0, "dns_failure": 0}
		for time.Now().Before(until) {
			resp, err := client.Get("https://192.0.2.1/probe")
			if err == nil {
				body, e := io.ReadAll(io.LimitReader(resp.Body, 1025))
				resp.Body.Close()
				if e == nil && resp.StatusCode == 200 && string(body) == "PURELINE_SYNTHETIC_NETWORK_OK" && resp.TLS != nil && len(resp.TLS.VerifiedChains) > 0 {
					counts["http_success"]++
				} else {
					counts["http_failure"]++
				}
			} else {
				counts["http_failure"]++
			}
			ctx, cancel := context.WithTimeout(context.Background(), 500*time.Millisecond)
			_, err = tnet.LookupContextHost(ctx, "dual.pureline.invalid")
			cancel()
			if err == nil {
				counts["dns_success"]++
			} else {
				counts["dns_failure"]++
			}
			counts["cycles"]++
			progress, _ := json.Marshal(map[string]any{"counts": counts, "elapsed_ms": time.Since(began).Milliseconds(), "tls_verification_disabled": false})
			os.WriteFile(*output+".hold-progress.new", progress, 0600)
			os.Rename(*output+".hold-progress.new", *output+".hold-progress.json")
			time.Sleep(150 * time.Millisecond)
		}
	}
	fmt.Printf("synthetic_ip_family_probe_complete cases=%d\n", len(rows))
}
