package main

import (
	"bufio"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"maps"
	mrand "math/rand/v2"
	"os"
	"os/signal"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/libp2p/go-libp2p"
	pubsub "github.com/libp2p/go-libp2p-pubsub"
	"github.com/libp2p/go-libp2p/core/peer"
)

// options are the settings used by the topology-observation experiment (observe/).
// Their zero values leave the node unchanged.
type options struct {
	traceDir  string        // write locally observed GossipSub events to traceDir/<id>.json on exit
	hopDelay  time.Duration // added validator wait before forwarding and application delivery
	hopJitter time.Duration // extra uniform random wait in [0, hopJitter] per message
	padBytes  int           // random payload bytes per signature message
}

func main() {
	setup := flag.Bool("setup", false, "Create the 19 signing keys")
	signer := flag.String("id", "A", "Signer ID: A through S")
	readyPeers := flag.Int("ready-peers", nodeCount-1, "Number of subscribed peers required for readiness")
	observe := flag.Bool("observe", false, "Enable local peer snapshots and include signers in the quorum report")
	var opts options
	flag.StringVar(&opts.traceDir, "trace-dir", "", "Write locally observed GossipSub events to DIR/<id>.json on exit")
	flag.DurationVar(&opts.hopDelay, "hop-delay", 0, "Wait this long before forwarding each message")
	flag.DurationVar(&opts.hopJitter, "hop-jitter", 0, "Add a uniform random wait in [0, hop-jitter] before forwarding")
	flag.IntVar(&opts.padBytes, "pad", 0, "Random payload bytes added to each signature message")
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
	if err := runNode(ctx, *signer, addresses, *readyPeers, *observe, opts); err != nil && ctx.Err() == nil {
		log.Fatal(err)
	}
}

func runNode(ctx context.Context, signer string, addresses []string, readyPeers int, observe bool, opts options) error {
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
	rec := &recorder{}
	var gossipOptions []pubsub.Option
	if opts.traceDir != "" {
		gossipOptions = append(gossipOptions, pubsub.WithRawTracer(rec))
		defer func() {
			if err := rec.write(filepath.Join(opts.traceDir, signer+".json")); err != nil {
				log.Println(err)
			}
		}()
	}
	gossip, err := pubsub.NewGossipSub(ctx, node, gossipOptions...)
	if err != nil {
		return err
	}
	if err := delayForwarding(gossip, opts.hopDelay, opts.hopJitter); err != nil {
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
		for scanner.Scan() {
			line := scanner.Text()
			if observe && line == "SNAPSHOT" {
				// Transport connections and known topic subscribers are separate observations.
				data, err := json.Marshal(map[string][]peer.ID{
					"direct": node.Network().Peers(),
					"topic":  topic.ListPeers(),
				})
				if err != nil {
					log.Println(err)
					break
				}
				fmt.Printf("Snapshot: %s\n", data)
				continue
			}
			input <- line
			break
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
		var publishAt time.Time
		event, publishAt = parseEvent(value)
		time.Sleep(time.Until(publishAt))
	}
	if event == "" {
		return fmt.Errorf("event must not be empty")
	}
	own := eventSignature{Event: event, Signer: signer, Signature: ed25519.Sign(privateKey, []byte(event))}
	if opts.padBytes > 0 {
		own.Payload = make([]byte, opts.padBytes)
		if _, err := rand.Read(own.Payload); err != nil {
			return err
		}
	}
	data, err := json.Marshal(own)
	if err != nil {
		return err
	}
	// Keep shutdown responsive while the library is publishing.
	published := make(chan error, 1)
	rec.add(traceRow{Kind: kindPublish, Size: len(data)})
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
			report := "Quorum reached: " + event
			if observe {
				report += " | " + strings.Join(slices.Sorted(maps.Keys(collected[event])), " ")
			}
			fmt.Println(report)
			break
		}
	}
	// Stay connected to forward messages until the launcher stops this node.
	<-ctx.Done()
	return nil
}

// delayForwarding holds each received message for delay plus a random jitter before it is
// forwarded or delivered to the application. Copies are traced before this local wait;
// downstream arrival times include the wait at upstream nodes.
func delayForwarding(gossip *pubsub.PubSub, delay, jitter time.Duration) error {
	if delay <= 0 && jitter <= 0 {
		return nil
	}
	return gossip.RegisterTopicValidator("quorum", func(ctx context.Context, _ peer.ID, _ *pubsub.Message) bool {
		select {
		case <-time.After(delay + time.Duration(mrand.Int64N(int64(jitter)+1))):
			return true
		case <-ctx.Done():
			return false
		}
	})
}

// parseEvent splits "EVENT UNIX_NANOS", which asks every node to publish at the same instant.
// A plain "EVENT" publishes immediately (the zero time is already past).
func parseEvent(line string) (string, time.Time) {
	event, at, ok := strings.Cut(line, " ")
	if !ok {
		return line, time.Time{}
	}
	ns, err := strconv.ParseInt(at, 10, 64)
	if err != nil {
		return event, time.Time{}
	}
	return event, time.Unix(0, ns)
}
