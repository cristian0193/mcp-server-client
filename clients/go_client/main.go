// MCP client en Go (SDK oficial github.com/modelcontextprotocol/go-sdk) contra el
// MISMO server Python. Demuestra que MCP es un protocolo agnóstico del lenguaje:
// Go y Python solo comparten JSON-RPC sobre HTTP.
//
// Uso:
//
//	go run . [-url http://127.0.0.1:8000/mcp] [-query Borges]
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func printResult(res *mcp.CallToolResult) {
	if res.IsError {
		fmt.Print("ERROR: ")
	}
	if res.StructuredContent != nil {
		b, _ := json.MarshalIndent(res.StructuredContent, "", "  ")
		fmt.Println(string(b))
		return
	}
	for _, c := range res.Content {
		if t, ok := c.(*mcp.TextContent); ok {
			fmt.Println(t.Text)
		}
	}
}

func main() {
	url := flag.String("url", "http://127.0.0.1:8000/mcp", "endpoint Streamable HTTP del MCP server")
	query := flag.String("query", "Borges", "texto a buscar")
	flag.Parse()

	ctx := context.Background()
	client := mcp.NewClient(&mcp.Implementation{Name: "go-client", Version: "1.0"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: *url}, nil)
	if err != nil {
		log.Fatalf("no se pudo conectar: %v", err)
	}
	defer session.Close()

	if init := session.InitializeResult(); init != nil && init.ServerInfo != nil {
		fmt.Printf("Conectado a %s (protocolo %s)\n\n", init.ServerInfo.Name, init.ProtocolVersion)
	}

	tools, err := session.ListTools(ctx, nil)
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println("== Tools ==")
	for _, t := range tools.Tools {
		fmt.Printf("  - %s\n", t.Name)
	}

	fmt.Printf("\n== call_tool search_books(query=%q) ==\n", *query)
	res, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name:      "search_books",
		Arguments: map[string]any{"query": *query},
	})
	if err != nil {
		log.Fatal(err)
	}
	printResult(res)

	fmt.Println("\n== call_tool list_loans ==")
	res, err = session.CallTool(ctx, &mcp.CallToolParams{Name: "list_loans", Arguments: map[string]any{}})
	if err != nil {
		log.Fatal(err)
	}
	printResult(res)

	fmt.Println("\n== read_resource library://stats ==")
	rr, err := session.ReadResource(ctx, &mcp.ReadResourceParams{URI: "library://stats"})
	if err != nil {
		log.Fatal(err)
	}
	for _, c := range rr.Contents {
		fmt.Println(c.Text)
	}
}
