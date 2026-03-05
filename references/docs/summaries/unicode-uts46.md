# Unicode UTS #46 (TR46) IDNA Compatibility Processing (Summary)

Source: https://www.unicode.org/reports/tr46/

What it is

- A Unicode Technical Standard that defines "IDNA compatibility processing".
- It exists because client software had to bridge IDNA2003 -> IDNA2008 differences.
- In practice, major implementations use *nontransitional processing* now.

Key takeaways for email servers

- Domain names in email addresses and DNS lookups must have a clear IDNA strategy.
- TR46 provides:
  - mapping (case/compatibility) + NFC normalization
  - ToASCII / ToUnicode algorithms around punycode (`xn--` labels)
  - transitional vs nontransitional handling of a small set of "deviation" characters

Processing outline (conceptual)

- Map code points using the IDNA mapping table
- Normalize to NFC
- Split labels on dot separators
- Convert/validate punycode labels (`xn--...`) and validate label rules

Operational guidance

- Prefer nontransitional processing.
- Store/persist a stable ASCII form (A-label/punycode) for DNS operations.
- Be careful about security issues around confusables; TR46 points to UTR36/UTS39.
