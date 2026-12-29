# Local inference access

Keep Ollama on loopback for local workers. For remote access, place a Cloudflare Tunnel behind an Access application with a service token policy. Limit the route to the required inference operations. Configure the backend with the protected URL and its server-side Access credentials. Keep tunnel credentials outside the repository.
