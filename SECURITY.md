# Security

## Reporting a vulnerability

Please report security problems privately through
[GitHub's vulnerability reporting](https://github.com/novye7/earthdots/security/advisories/new), not in a
public issue. Describe what you found and how to reproduce it. You can expect a first reply within a week.

Fixes are released for the latest version.

## What Earthdots is designed for

Earthdots is a single-user tool that runs on your own computer. It holds API keys and can spend money with
them, so it is built to be reachable by you alone.

- **It listens on `127.0.0.1` only.** There is no option to bind to another address.
- **It checks who is asking.** Requests whose `Host` is not a loopback name are rejected, which defeats DNS
  rebinding. Requests that change state are rejected when they come from another website.
- **Keys do not leave through Earthdots.** A key is sent to its provider's base URL and nowhere else. The
  API never returns a key, and keys are not written to runs or exports.
- **Keys are stored in plain text.** They are kept in the local SQLite database, which is created readable
  by your user account only. Anyone who can read your files can read them. To keep keys out of the database
  altogether, have providers read them from environment variables.
- **It loads nothing from the network.** The interface is served from the package, with no analytics, fonts
  or scripts from elsewhere. The only outbound connections are the requests to providers you configure.

## What it is not designed for

- **Being exposed to a network.** There is no login. Do not put Earthdots behind a reverse proxy, a tunnel
  or a port forward; whoever reaches it can spend your credits.
- **Shared machines.** Other users of the computer who can connect to its loopback interface can use the
  app while it is running.
- **Untrusted providers.** Your key and every prompt are sent to the base URL you enter. Only add endpoints
  you trust, and prefer a key with a spending limit.

## Sharing results

A JSONL export contains request bodies, raw responses and response headers. It does not contain keys, but
response headers can carry account or request identifiers. Look through an export before you publish it.

## In scope

Reports are especially welcome for: reaching the API from another website or another machine, any path by
which a key appears in a response, an export or a log, reading files outside the packaged interface
through the web server, and ways to make a run send requests the user did not ask for.
