# Security

mobile-journey-finder asks a model to search the public web. Then it opens the pages the
model cites, to check its quotes. Strangers write those pages, so both steps are fenced in.

- How the fences work: [docs/safety.md](docs/safety.md)
- What is sent where: [docs/what-leaves-your-machine.md](docs/what-leaves-your-machine.md)
- How pages are opened: [docs/checking-quotes.md](docs/checking-quotes.md)

## Reporting a problem

Please report a vulnerability privately through GitHub: the repository's **Security** tab,
then **Report a vulnerability**. Do not open a public issue for it.

Say what you ran, what happened, and what should have happened. Examples of what counts:

- the quote check reaching a private or local address
- a web page making the model or the tool do more than research
- a password, token or key ending up in a message, a log or the output folder
- writing files outside the folder it was given

You will get an answer within a week. Fixes are released when ready. The reporter is
credited unless they prefer not to be.

## Supported versions

Only the latest release is supported.
