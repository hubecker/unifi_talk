# ⚠️ Experimental POC: Audio calls from Home Assistant through UniFi Talk

> **Proof of concept, not a supported feature or release.** This is a setup and
> test guide only. It does not add SIP, RTP, a softphone, or a dashboard card to
> the `unifi_talk` integration. It relies on the separate
> [VoIP Stack integration](https://github.com/n-IA-hane/esphome-intercom) as the
> browser phone and SIP/audio bridge. Interoperability with your UniFi Talk
> console has not yet been verified. Test on a dedicated extension and trusted
> LAN; do not rely on it for emergency or production calling.

## Intended test

- Show a browser phone on a Home Assistant dashboard.
- Place an audio call from that phone to a UniFi Talk extension.
- Receive calls addressed to a dedicated UniFi Talk extension in the HA browser
  phone.

Video, PSTN calling, control of existing Talk phone calls, and production
availability are out of scope.

## Prerequisites

- Install and configure VoIP Stack using its
  [installation guide](https://github.com/n-IA-hane/esphome-intercom/blob/main/docs/DEPLOYMENT_GUIDE.md).
- Add its browser phone card to a dashboard and allow microphone access. First
  test a local VoIP Stack call.
- Create or choose a dedicated UniFi Talk user/extension for the bridge. Do not
  reuse a physical phone's extension: a SIP registration may replace that
  extension's active registration.
- Ensure Home Assistant can reach the UniFi Console over the trusted LAN.

## Configure the registered Talk line

In **Settings → Devices & services → VoIP Stack → Add SIP trunk**, add a
registered line with these initial values:

| VoIP Stack field | Initial value |
| --- | --- |
| Name | `UniFi Talk` |
| Register the trunk | Enabled |
| Server | UniFi Console LAN IP, for example `192.168.1.1` |
| SIP port | `5060` |
| Transport | `UDP` |
| Username / auth username | Dedicated Talk extension, including leading zeroes, e.g. `0015` |
| Password | That Talk user's `sip_password` |
| Domain (if requested) | Start with the Console LAN IP |
| Fallback destination | The Home Assistant browser phone |
| Audio codecs | Start with PCMU; add PCMA if needed |

The unofficial Talk API reference documents `ext` and `sip_password` in
`GET /proxy/talk/api/users`; the SIP password is a secret. Enter it only in
the trunk credential field. Do not put it in dashboard YAML, automations, issue
reports, or entity attributes.

## Test in stages

1. Confirm the trunk shows registered/available in VoIP Stack.
2. From the browser phone, call a known Talk extension. If the dial plan treats
   the digits as a local extension, add a VoIP Stack contact/route for that Talk
   destination and explicitly select the `UniFi Talk` trunk.
3. From an existing Talk phone, call the dedicated bridge extension. Confirm
   the HA browser phone rings and can answer with two-way audio.
4. Check audio in both directions. Hang up from each side and confirm the call
   is released.

Treat successful SIP registration, outbound calling, inbound calling, and
two-way audio as separate results. If registration succeeds but calls do not
route, collect redacted SIP status codes and VoIP Stack diagnostics. Never
include SIP passwords or API tokens in diagnostics or screenshots.

This configuration has not been tested against the user's console. The
reverse-engineered Talk reference documents internal-extension calling and SIP
registration, but that alone does not establish interoperability with VoIP
Stack or prove inbound calls and audio work on a particular Talk release.

## Network

Keep SIP and RTP traffic on the trusted LAN for this trial. The Talk SIP
reference describes SIP on UDP port 5060 and audio as RTP/UDP negotiated in
SDP. Do not expose SIP or RTP ports to the internet. If Home Assistant and the
Console are on separate VLANs, permit the signaling and negotiated RTP traffic
between them, and disable SIP ALG if it alters SIP packets.

## References

- [VoIP Stack browser phone and SIP trunk guide](https://github.com/n-IA-hane/esphome-intercom/blob/main/docs/USER_GUIDE.md)
- [UniFi Talk API: SIP credentials, registration, and call flow](https://github.com/millsbrandon/UniFi-Talk-API/blob/main/docs/endpoints/sip.md)
- [UniFi Talk API reference](https://github.com/millsbrandon/UniFi-Talk-API/blob/main/docs/API_REFERENCE.md)
