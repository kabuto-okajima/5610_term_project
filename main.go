package main

import (
	"bufio"
	"context"
	"crypto/ed25519"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/libp2p/go-libp2p"
	pubsub "github.com/libp2p/go-libp2p-pubsub"
	"github.com/libp2p/go-libp2p/core/peer"
)

func main() {
	setup := flag.Bool("setup", false, "Create the 19 signing keys")
	signer := flag.String("id", "A", "Signer ID: A through S")
	readyPeers := flag.Int("ready-peers", nodeCount-1, "Number of subscribed peers required for readiness")
	var addresses []string
	flag.Func("peer", "Peer address; may be repeated", func(address string) error {
		addresses = append(addresses, address)
		return nil
	})
	flag.Parse()
	if *setup {
		if err := createKeys(); err != nil {
			log.Fatal(err)
		}
		return
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := runNode(ctx, *signer, addresses, *readyPeers); err != nil && ctx.Err() == nil {
		log.Fatal(err)
	}
}

func runNode(ctx context.Context, signer string, addresses []string, readyPeers int) error {
	if readyPeers < 1 || readyPeers >= nodeCount {
		return fmt.Errorf("ready-peers must be between 1 and %d", nodeCount-1)
	}
	privateKey, signers, err := loadKeys(signer)
	if err != nil {
		return err
	}
	node, err := libp2p.New(libp2p.ListenAddrStrings("/ip4/127.0.0.1/tcp/0"))
	if err != nil {
		return err
	}
	defer func() {
		if err := node.Close(); err != nil {
			log.Println(err)
		}
	}()
	gossip, err := pubsub.NewGossipSub(ctx, node)
	if err != nil {
		return err
	}
	topic, err := gossip.Join("quorum")
	if err != nil {
		return err
	}
	subscription, err := topic.Subscribe()
	if err != nil {
		return err
	}
	for _, address := range addresses {
		remote, err := peer.AddrInfoFromString(address)
		if err != nil {
			return err
		}
		if err := node.Connect(ctx, *remote); err != nil {
			return err
		}
	}
	for _, address := range node.Addrs() {
		fmt.Printf("Address: %s/p2p/%s\n", address, node.ID())
	}
	for len(topic.ListPeers()) < readyPeers {
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(50 * time.Millisecond):
		}
	}
	fmt.Println("Ready")

	// Read one event while allowing shutdown if stdin is idle.
	input := make(chan string, 1)
	scanner := bufio.NewScanner(os.Stdin)
	go func() {
		if scanner.Scan() {
			input <- scanner.Text()
		}
		close(input)
	}()
	var event string
	select {
	case <-ctx.Done():
		return nil
	case value, open := <-input:
		if !open {
			return scanner.Err()
		}
		event = value
	}
	if event == "" {
		return fmt.Errorf("event must not be empty")
	}
	own := eventSignature{Event: event, Signer: signer, Signature: ed25519.Sign(privateKey, []byte(event))}
	data, err := json.Marshal(own)
	if err != nil {
		return err
	}
	// Keep shutdown responsive while the library is publishing.
	published := make(chan error, 1)
	go func() {
		published <- topic.Publish(ctx, data, pubsub.WithReadiness(pubsub.MinTopicSize(1)))
	}()
	select {
	case <-ctx.Done():
		return nil
	case err := <-published:
		if err != nil {
			return err
		}
	}
	collected := make(map[string]map[string]bool)
	for {
		message, err := subscription.Next(ctx)
		if err != nil {
			return err
		}
		var vote eventSignature
		if json.Unmarshal(message.Data, &vote) != nil || vote.Event != event {
			continue
		}
		count, err := countSignature(signers, collected, vote)
		if err != nil {
			log.Println(err)
			continue
		}
		if count == quorumSize {
			fmt.Println("Quorum reached:", event)
			break
		}
	}
	// Stay connected to forward messages until the launcher stops this node.
	<-ctx.Done()
	return nil
}
