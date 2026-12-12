package main

import (
	"flag"
	"log"
	"net/http"

	"github.com/complibot/crawler/internal/server"
)

func main() {
	addr := flag.String("addr", ":8081", "listen address")
	flag.Parse()

	log.Printf("crawler listening on %s", *addr)
	if err := http.ListenAndServe(*addr, server.New()); err != nil {
		log.Fatal(err)
	}
}
