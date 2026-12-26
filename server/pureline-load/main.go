// Load test parts for the Pureline proxy: "origin" (websites) and "browse" (many devices, each on
// its own tunnel address).
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"encoding/json"
	"flag"
	"fmt"
	"image"
	"image/color"
	"image/jpeg"
	"io"
	"log"
	mrand "math/rand"
	"net"
	"net/http"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

func picture(size int) []byte { // a JPEG of about this many bytes
	for side := 120; ; side += 40 {
		m := image.NewRGBA(image.Rect(0, 0, side*4/3, side))
		r := mrand.New(mrand.NewSource(int64(side)))
		for y := 0; y < side; y++ {
			for x := 0; x < side*4/3; x++ {
				m.Set(x, y, color.RGBA{uint8(x + r.Intn(40)), uint8(y + r.Intn(40)), uint8(r.Intn(60)), 255})
			}
		}
		var b bytes.Buffer
		jpeg.Encode(&b, m, &jpeg.Options{Quality: 75})
		if b.Len() >= size {
			return b.Bytes()
		}
	}
}

var pic = picture(35000)

func origin(addr, cert, key string) {
	text := make([]byte, 4<<20)
	rand.Read(text) // compressed files are random bytes to everybody on the way
	page := []byte("<!doctype html><html><head><title>t</title></head><body>" + strings.Repeat("<p>hello world of pages</p>", 4500))
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
		switch p[0] {
		case "img": // the same name always gives the same bytes, another name others
			w.Header().Set("Content-Type", "image/jpeg")
			d := sha256.Sum256([]byte(r.URL.Path))
			w.Header().Set("Content-Length", strconv.Itoa(len(pic)+32))
			w.Write(pic)
			w.Write(d[:])
		case "raw":
			n, _ := strconv.Atoi(p[1])
			w.Header().Set("Content-Type", map[string]string{"js": "application/javascript", "css": "text/css", "font": "font/woff2", "bin": "application/zip"}[p[2]])
			w.Header().Set("Content-Length", strconv.Itoa(n))
			for n > 0 {
				k := min(n, len(text))
				if _, e := w.Write(text[:k]); e != nil {
					return
				}
				n -= k
			}
		default:
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Write(page)
		}
	})
	s := &http.Server{Addr: addr, Handler: h, ErrorLog: log.New(io.Discard, "", 0)}
	log.Fatal(s.ListenAndServeTLS(cert, key))
}

type tally struct {
	sync.Mutex
	page, img, fresh []float64
	ok, bad, held    int
	bytes            int64
	why              map[string]int
}

func pct(v []float64, p float64) float64 {
	if len(v) == 0 {
		return -1
	}
	sort.Float64s(v)
	return v[min(len(v)-1, int(p*float64(len(v))))]
}

func browse(first, n int, think, length, warm time.Duration, target string, mode string, imgs int, newShare float64) {
	var t tally
	t.why = map[string]int{}
	begin := time.Now()
	measured := func(s time.Time) bool { return s.Sub(begin) > warm }
	ctx, cancel := context.WithDeadline(context.Background(), begin.Add(length))
	defer cancel()
	var wg sync.WaitGroup
	for i := first; i < first+n; i++ {
		src := net.IPv4(10, 64, byte(i>>8), byte(i))
		d := &net.Dialer{LocalAddr: &net.TCPAddr{IP: src}, Timeout: 20 * time.Second}
		tr := &http.Transport{DialContext: func(c context.Context, _, _ string) (net.Conn, error) { return d.DialContext(c, "tcp", target) },
			TLSClientConfig: &tls.Config{InsecureSkipVerify: true}, ForceAttemptHTTP2: true, IdleConnTimeout: 30 * time.Second, DisableCompression: true}
		cl := &http.Client{Transport: tr, Timeout: 60 * time.Second}
		get := func(host, path, dest, accept string) (bool, *http.Response, int64) {
			q, _ := http.NewRequestWithContext(ctx, "GET", "https://"+host+path, nil)
			q.Header.Set("Sec-Fetch-Dest", dest)
			q.Header.Set("Accept", accept)
			q.Header.Set("User-Agent", "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)")
			s := time.Now()
			r, e := cl.Do(q)
			var k int64
			if e == nil {
				k, e = io.Copy(io.Discard, r.Body)
				r.Body.Close()
			}
			if ctx.Err() != nil {
				return false, nil, 0
			}
			if measured(s) {
				t.Lock()
				t.bytes += k
				if e != nil || r.StatusCode != 200 {
					t.bad++
					w := "status"
					if e != nil {
						w = e.Error()
						w = w[max(0, len(w)-50):]
					}
					t.why[w]++
				} else {
					t.ok++
				}
				t.Unlock()
			}
			return e == nil && r.StatusCode == 200, r, k
		}
		rnd := mrand.New(mrand.NewSource(int64(i) + time.Now().UnixNano()))
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			if mode == "download" {
				for ctx.Err() == nil {
					get("dl.site.test", "/raw/8000000/bin", "empty", "*/*")
				}
				return
			}
			if mode == "video" { // 4 Mbit/s: a 2 second piece every 2 seconds
				time.Sleep(time.Duration(rnd.Int63n(2000)) * time.Millisecond)
				tick := time.NewTicker(2 * time.Second)
				for ctx.Err() == nil {
					s := time.Now()
					if ok, _, _ := get("v.site.test", "/raw/1000000/bin", "empty", "*/*"); ok && measured(s) {
						t.Lock()
						t.page = append(t.page, time.Since(s).Seconds())
						t.Unlock()
					}
					<-tick.C
				}
				return
			}
			time.Sleep(time.Duration(rnd.Int63n(int64(think))))
			for ctx.Err() == nil {
				s := time.Now()
				ok, _, _ := get("www.site.test", "/", "document", "text/html")
				var all sync.WaitGroup
				one := func(host, path, dest, accept string, fresh bool) {
					defer all.Done()
					b := time.Now()
					ok, r, _ := get(host, path, dest, accept)
					if ok && dest == "image" && measured(b) {
						t.Lock()
						t.img = append(t.img, time.Since(b).Seconds())
						if fresh {
							t.fresh = append(t.fresh, time.Since(b).Seconds())
						}
						if r.Header.Get("X-Local-Image-Filter") == "replace" {
							t.held++
							t.why["placeholder "+r.Header.Get("X-Local-Image-Filter-Reason")]++
						}
						t.Unlock()
					}
				}
				hosts := []string{"www.site.test", "a.cdn.test", "b.cdn.test", "c.cdn.test"}
				for k := 0; k < 40; k++ {
					all.Add(1)
					kind, dest, size := "js", "script", 25000
					if k%5 == 3 {
						kind, dest, size = "css", "style", 10000
					} else if k%5 == 4 {
						kind, dest, size = "font", "font", 30000
					}
					go one(hosts[k%4], fmt.Sprintf("/raw/%d/%s/%d", size, kind, k), dest, "*/*", false)
				}
				for k := 0; k < imgs; k++ {
					all.Add(1)
					fresh := rnd.Float64() < newShare
					name := fmt.Sprintf("/img/shared/%d", rnd.Intn(300))
					if fresh {
						name = fmt.Sprintf("/img/%d/%d", i, rnd.Int63())
					}
					go one(hosts[1+k%3], name, "image", "image/avif,image/webp,*/*", fresh)
				}
				all.Wait()
				if ok && ctx.Err() == nil && measured(s) {
					t.Lock()
					t.page = append(t.page, time.Since(s).Seconds())
					t.Unlock()
				}
				select {
				case <-ctx.Done():
				case <-time.After(time.Until(s.Add(time.Duration(float64(think) * (.6 + .8*rnd.Float64()))))):
				}
			}
		}(i)
	}
	wg.Wait()
	secs := (length - warm).Seconds()
	out, _ := json.Marshal(map[string]any{"mode": mode, "devices": n, "requests_per_s": float64(t.ok) / secs, "failed": t.bad, "placeholders": t.held, "images": len(t.img),
		"new_images_per_s": float64(len(t.fresh)) / secs, "mbit_s": float64(t.bytes) * 8 / secs / 1e6, "pages": len(t.page),
		"page_p50": pct(t.page, .5), "page_p95": pct(t.page, .95), "img_new_p50": pct(t.fresh, .5), "img_new_p95": pct(t.fresh, .95), "why": t.why})
	fmt.Println(string(out))
}

func main() {
	log.SetFlags(0)
	f := flag.NewFlagSet("x", flag.ExitOnError)
	addr := f.String("addr", "", "")
	cert := f.String("cert", "", "")
	key := f.String("key", "", "")
	first := f.Int("first", 1, "")
	n := f.Int("n", 1, "")
	think := f.Duration("think", 30*time.Second, "")
	length := f.Duration("length", 45*time.Second, "")
	warm := f.Duration("warm", 12*time.Second, "")
	mode := f.String("mode", "pages", "")
	imgs := f.Int("imgs", 30, "")
	fresh := f.Float64("new", .35, "")
	f.Parse(os.Args[2:])
	switch os.Args[1] {
	case "origin":
		origin(*addr, *cert, *key)
	case "browse":
		browse(*first, *n, *think, *length, *warm, *addr, *mode, *imgs, *fresh)
	}
}
