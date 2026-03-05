# IANA IMAP Response Codes (Summary)

Source: https://www.iana.org/assignments/imap-response-codes/

What these are

- Bracketed response codes used in tagged and some untagged IMAP responses:
  - `OK [ALERT] ...`
  - `NO [TRYCREATE] ...`
- The registry is the canonical list; unknown response codes should be ignored by clients.

Codes you will likely need for a minimal server

- `ALERT`: user-visible alert
- `BADCHARSET`: charset not supported
- `PARSE`: parsing failed
- `PERMANENTFLAGS`: which flags can be permanently changed
- `READ-ONLY` / `READ-WRITE`: mailbox state after SELECT/EXAMINE
- `TRYCREATE`: hint that creating mailbox might fix it
- `UIDNEXT`, `UIDVALIDITY`, `UNSEEN`: mailbox metadata clients cache

Codes used by common extensions

- UIDPLUS: `UIDNOTSTICKY`, `APPENDUID`, `COPYUID`
- CONDSTORE/QRESYNC family uses: `HIGHESTMODSEQ`, `NOMODSEQ`, `MODIFIED`
