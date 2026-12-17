"""Initial seed data: 21 L1 scenarios, interactive runbook diagnostics, and Company Glossary."""

from __future__ import annotations

from app.db.models import DiagnosticItem, GlossaryEntry, Scenario


def get_initial_scenarios() -> list[Scenario]:
    """21 ready-to-use scenarios derived from templates.md, runbooks, and Backlog Cases CSV."""
    return [
        # 1. Open / Unclosed Round
        Scenario(
            code="RND-OPEN-ISF",
            title="Open / Unclosed Round (Timeout + Insufficient Funds)",
            category="Round",
            starred=True,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Round Check - Open/Unclosed Round",
            default_reasoning=(
                "The operator requested a check for an open/unclosed round. "
                "Logs show the first wager request timed out and the subsequent retry failed due to insufficient funds."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We checked the logs for the round that remains open and saw that the first wager request failed due to a timeout, "
                "and the second wager request failed due to insufficient funds. We also noticed that the same pattern happened in another "
                "occurrence and the game remained open as well.\n\n"
                "From what we see, this may be related to how this flow is handled on your side during those errors. "
                "Please find attached the screenshots showing both errors for your reference.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "Share ONLY Operator Request & Operator Response screenshots showing timeout + insufficient funds. "
                "Never share Provider Request/Response or Full Log."
            ),
            default_where_sits="Operator",
            default_stage="Resolved",
            sort_order=10,
        ),
        # 2. Round Details & Hand History Delivery
        Scenario(
            code="RND-DETAILS",
            title="Round Details & Hand History Delivery",
            category="Round",
            starred=True,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Round Details",
            default_reasoning="The operator requested round details and hand history visuals for round [Round ID].",
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "Please find the requested round details and history attached for your reference "
                "(Round ID: [Round ID], Player ID: [Player ID], Game: [Game]).\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "Attach ONLY Operator Request, Operator Response, and Round History visuals (if available). "
                "If visuals are unavailable, do not mention their absence unless the operator insists."
            ),
            default_where_sits="Unclear",
            default_stage="Resolved",
            sort_order=20,
        ),
        # 3. Round Details / Dispute Escalation to Provider
        Scenario(
            code="RND-ESC-PROV",
            title="Round Details / Hand History — Escalated to Provider",
            category="Escalation",
            starred=False,
            default_case_state="Pending",
            default_actions_taken="Waiting on provider",
            default_escalated_to="Provider",
            default_issue_summary="Round Details / Outcome Dispute",
            default_reasoning=(
                "The operator requested full hand history / outcome verification for round [Round ID]. "
                "Escalated to the provider for verification."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We have escalated this request to the game provider to verify the round details and retrieve the complete hand history. "
                "We will keep you updated as soon as we receive their response.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "When opening the provider ticket, use Internal Player ID (not Operator Player ID), "
                "include UTC timestamp, Round ID, Game, and Operator/Casino name."
            ),
            default_where_sits="Provider",
            default_stage="Provider",
            default_why_unresolved="Waiting on provider",
            default_next_action="Follow up with the provider after 24 hours without a reply",
            default_priority="Low",
            sort_order=30,
        ),
        # 4. Round Legitimacy — Platform-Side Verification Only
        Scenario(
            code="FRD-PLATFORM-OK",
            title="Round Legitimacy — Platform-Side Verification Only",
            category="Fraud",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Round Legitimacy Check",
            default_reasoning=(
                "The operator requested a round legitimacy check for Round ID [Round ID]. "
                "Platform logs and transaction records show normal processing with no technical issues."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We checked the logs and transaction records on our end for the reported round, and everything processed normally "
                "with no technical issues found.\n\n"
                "While formal gameplay audits are handled by the game provider, everything looks normal on our side. "
                "We've attached the round details and screenshots for your reference.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Never state that a player did or did not commit fraud; report only factual platform records.",
            default_where_sits="Unclear",
            default_stage="Resolved",
            sort_order=40,
        ),
        # 5. Evolution Legitimacy — Below 5,000 Threshold
        Scenario(
            code="FRD-EVO-UNDER5K",
            title="Evolution Legitimacy — Below 5,000 EUR/USD Threshold",
            category="Fraud",
            starred=True,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Round Legitimacy Check (Evolution)",
            default_reasoning=(
                "The operator requested an Evolution legitimacy check for Player [Player ID]. "
                "Cumulative net win over the past 30 days is below the mandatory 5,000 EUR/USD threshold."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "Regarding the legitimacy check for Player [Player ID], what we can see from our side appears normal.\n\n"
                "Please note that official legitimacy investigations into betting activity are handled directly by the Evolution Risk Team "
                "and require the player to reach a minimum net win of 5,000 EUR/USD over a 30-day period. Since this player's cumulative "
                "winnings have not reached that minimum threshold, we cannot submit the case to the provider for a formal investigation.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "Confirm 30-day cumulative net win is strictly under 5,000 EUR/USD in Backoffice Player Overview before declining. "
                "Applies to Evolution and its brands only."
            ),
            default_where_sits="Unclear",
            default_provider="Evolution",
            default_stage="Resolved",
            sort_order=50,
        ),
        # 6. Evolution Legitimacy — Above 5,000 Escalation
        Scenario(
            code="FRD-EVO-OVER5K",
            title="Evolution Legitimacy — Above 5,000 EUR/USD (Escalation)",
            category="Fraud",
            starred=True,
            default_case_state="Pending",
            default_actions_taken="Escalated",
            default_escalated_to="Evolution",
            default_issue_summary="Round Legitimacy Check (Evolution > 5k)",
            default_reasoning=(
                "The operator requested a legitimacy investigation for Player [Player ID]. "
                "Preliminary review confirmed 30-day cumulative net win exceeds 5,000 EUR/USD; escalated to Evolution Risk Team."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We reviewed the preliminary details and confirmed that the player has exceeded the 5,000 EUR/USD minimum net win "
                "threshold required for a formal review.\n\n"
                "We are escalating this case to Evolution for a thorough investigation and will keep you updated as soon as we have any news.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "Include Operator/Casino name, Game, Round ID, Internal Player ID, UTC time, amounts/currency, and reason in the Evolution ticket. "
                "Never imply fraud or promise an outcome to the operator."
            ),
            default_where_sits="Provider",
            default_provider="Evolution",
            default_stage="Provider",
            default_why_unresolved="Waiting on provider",
            default_next_action="Follow up with the provider after 24 hours without a reply",
            default_priority="Normal",
            is_money_related=True,
            sort_order=60,
        ),
        # 7. Provider Audit Update — Confirmed Legitimate
        Scenario(
            code="FRD-AUDIT-LEGIT",
            title="Provider Audit Update — Confirmed Legitimate",
            category="Fraud",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Legitimacy Audit Update — No Irregularities",
            default_reasoning=(
                "Provider completed the legitimacy investigation for Player [Player ID] and confirmed no irregularities "
                "in bets, game resolution, or balance updates."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for your patience.\n\n"
                "We have received the investigation update from the provider regarding user [Player ID] in the reported round.\n\n"
                "According to the game server logs, no irregularities were found:\n"
                "* The bets were accepted in the intended amount.\n"
                "* The game resolved in accordance with the real game outcome.\n"
                "* The user's balance was updated in accordance with the real game outcome.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Update the original pending case to Closed once the operator receives the provider's audit update.",
            default_where_sits="Provider",
            default_stage="Resolved",
            sort_order=70,
        ),
        # 8. Opposite Betting — Excluded Games (Evolution)
        Scenario(
            code="FRD-OPPBET-EXCL",
            title="Opposite Betting — Excluded Game Types (Evolution)",
            category="Fraud",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Opposite Betting Check — Excluded Game",
            default_reasoning=(
                "Operator requested an opposite betting check on an excluded Evolution game type "
                "(Baccarat, Lucky Baccarat, Bac Bo, Dragon Tiger, Top Card, or Super Andar Bahar). "
                "Informed operator to use Evolution BO Opposite Betting Search tool."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for your patience.\n\n"
                "We have received a response from Evolution's Risk Team regarding your opposite betting check request.\n\n"
                "Please be advised that Evolution does not perform regular opposite betting investigations for Baccarat, "
                "Lucky Baccarat, Bac Bo, Dragon Tiger, Top Card, and Super Andar Bahar. According to the provider, these checks "
                "can be performed directly through the Evolution BackOffice using the Opposite Betting Search tool.\n\n"
                "As a result, no formal investigation was carried out by Evolution's Risk Team for this request.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Applies specifically to Baccarat, Lucky Baccarat, Bac Bo, Dragon Tiger, Top Card, and Super Andar Bahar on Evolution.",
            default_where_sits="Provider",
            default_provider="Evolution",
            default_stage="Resolved",
            sort_order=80,
        ),
        # 9. Opposite Betting — Escalated to Provider
        Scenario(
            code="FRD-OPPBET-ESC",
            title="Opposite Betting Check — Escalated to Provider",
            category="Escalation",
            starred=False,
            default_case_state="Pending",
            default_actions_taken="Escalated",
            default_escalated_to="Provider",
            default_issue_summary="Opposite Betting Check",
            default_reasoning="The operator requested an opposite betting check for Player [Player ID]. Escalated to provider.",
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We have escalated your opposite betting check request for Player [Player ID] to the game provider "
                "and will keep you updated as soon as we receive their response.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Double-check if the game is on Evolution's excluded list before escalating. Use Internal Player ID with the provider.",
            default_where_sits="Provider",
            default_stage="Provider",
            default_why_unresolved="Waiting on provider",
            default_next_action="Follow up with the provider after 24 hours without a reply",
            default_priority="Normal",
            sort_order=90,
        ),
        # 10. Zero-Bet Rounds (Free Spins Mechanic)
        Scenario(
            code="RND-ZEROBET-FS",
            title="Zero-Bet Rounds Resulting in Wins (Free Spins Mechanic)",
            category="Round",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Zero-Bet Round with Payout (Free Spins)",
            default_reasoning=(
                "Operator questioned a round with 0 wager followed by a payout. "
                "Confirmed this is expected behavior caused by the game's built-in Free Spins bonus mechanic."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We reviewed the game mechanics and round logs for the reported session and can confirm this occurred because "
                "the game features a built-in Free Spins mechanic during rounds. Under these rules, bonus rounds are triggered "
                "without an associated wager amount (recorded as 0), and any resulting winnings are credited normally.\n\n"
                "Please find the screenshot of the game rules attached for your reference.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Attach a screenshot of the in-game rules explaining the Free Spins mechanic for clarity.",
            default_where_sits="Unclear",
            default_stage="Resolved",
            sort_order=100,
        ),
        # 11. Provider-Confirmed Irregularity / Dealer Error Corrected
        Scenario(
            code="RND-DEALER-FIX",
            title="Provider-Confirmed Irregularity / Dealer Error Corrected",
            category="Round",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Round Irregularity — Corrected by Provider",
            default_reasoning=(
                "Provider confirmed a table/dealer error occurred during round [Round ID] and their team corrected "
                "the settlement to match the proper outcome."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for your patience.\n\n"
                "We received an update from the provider regarding the reported round. They confirmed that during the game round "
                "an error occurred on the table, which has since been corrected by their relevant team so that the game resolved "
                "in accordance with the proper outcome. No further action is required.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Ensure both sides agree on the final settlement before marking the case Closed.",
            default_where_sits="Provider",
            default_stage="Resolved",
            sort_order=110,
        ),
        # 12. Multi-Wager Balance Discrepancy with Payload Breakdown
        Scenario(
            code="RND-BAL-MULTIWAGER",
            title="Multi-Wager Balance Discrepancy (Payload Breakdown)",
            category="Round",
            starred=True,
            default_case_state="In Progress",
            default_actions_taken="Waiting on operator",
            default_escalated_to="",
            default_issue_summary="Round Check - Balance Discrepancy",
            default_reasoning=(
                "Player claims a lower credit/balance than expected on round [Round ID]. "
                "Provided chronological wager/result sequence and operator request/response payloads for wallet verification."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "Please find the round history below for your reference:\n"
                "[Round History Screenshot]\n\n"
                "Upon reviewing our logs for this round ([Round ID]), we observed the following wager and result sequence:\n"
                "1. [Step 1 — First wager details & resulting balance]\n"
                "2. [Step 2 — Second wager details (e.g., timeout)]\n"
                "3. [Step 3 — Third wager details (e.g., insufficient funds)]\n"
                "4. [Step 4 — Result call details & final balance]\n\n"
                "Please find the request and response payloads attached/below for your review. Could you please check on your end "
                "how these transactions were processed and confirm whether everything is in order on your side?\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "MONEY INVOLVED: Only share Operator Request/Response payloads (never Provider payloads). "
                "If balance discrepancy remains unresolved or unclear, escalate internally immediately!"
            ),
            default_where_sits="Operator",
            default_stage="Waiting Operator",
            default_why_unresolved="Waiting on operator",
            default_next_action="Wait for the operator answer",
            default_priority="Normal",
            is_money_related=True,
            sort_order=120,
        ),
        # 13. Rollback Due to Timeouts
        Scenario(
            code="RND-ROLLBACK-TO",
            title="Rollback Reason — Series of Timeouts",
            category="Round",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Rollback Reason Inquiry",
            default_reasoning=(
                "Operator asked why a rollback occurred on round [Round ID]. "
                "Logs show wager/round requests timed out on the operator side, causing the provider to cancel and trigger a rollback."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We checked the transaction logs for round [Round ID] and confirmed that the rollback occurred because the initial "
                "transaction requests were not accepted in time due to timeouts on your side. As a result, the provider canceled "
                "the round and issued a rollback to return the wager amount.\n\n"
                "Please find the operator request and response logs attached for your reference.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Read both the original transaction and the rollback row logs. If a rollback fails to complete, escalate immediately.",
            default_where_sits="Operator",
            default_stage="Resolved",
            sort_order=130,
        ),
        # 14. Game Launch — Session Init / Auth Snag (Isolated)
        Scenario(
            code="LCH-AUTH-SNAG",
            title="Game Launch — Session Init / Auth Snag (Isolated)",
            category="Launch",
            starred=True,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Game Launch Failure — Auth / Session Snag",
            default_reasoning=(
                "Launch attempt for [Game] failed during user authentication (getAccount). "
                "Internal tests under similar conditions succeeded, indicating an isolated occurrence."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We checked the logs for this launch attempt and confirmed that an error was returned during the request. "
                "From what we saw, it may be related to a user authentication error when starting the game—meaning the launch ran "
                "into a snag while verifying the player session before the game finished opening. Since the games worked properly "
                "under similar conditions in our tests, this appears to have been an isolated occurrence during those launch attempts.\n\n"
                "Please try launching it again and let us know if the issue persists so we can check further.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Verify both launchGame and getAccount tabs in Search Game Launch. Check if other players/operators are affected.",
            default_where_sits="Operator",
            default_stage="Resolved",
            sort_order=140,
        ),
        # 15. Game Launch — Game Unavailable (Checking with Provider)
        Scenario(
            code="LCH-UNAVAILABLE",
            title="Game Launch — Game Unavailable (Checking with Provider)",
            category="Launch",
            starred=True,
            default_case_state="Pending",
            default_actions_taken="Waiting on provider",
            default_escalated_to="Provider",
            default_issue_summary="Game Launch Failure — Game Unavailable",
            default_reasoning=(
                "Launch logs for [Game] confirm session initialization failed because the game/table is currently "
                "unavailable on the provider side. Escalated to provider."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We reviewed the logs for the reported game launch failure ([Game]) and confirmed that the session could not be "
                "initialized because the game is currently unavailable. We are checking with the provider regarding this and will "
                "keep you updated on any developments.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Check Teams announcements & provider emails for scheduled maintenance first. Escalate as general incident if >= 3 operators are affected.",
            default_where_sits="Provider",
            default_stage="Provider",
            default_why_unresolved="Waiting on provider",
            default_next_action="Follow up with the provider after 24 hours without a reply",
            default_priority="Normal",
            sort_order=150,
        ),
        # 16. Game Launch — Player-Side Connection Issues
        Scenario(
            code="LCH-PLAYER-CONN",
            title="Game Launch — Player-Side Connection Issues (Provider OK)",
            category="Launch",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Game Launch Failure — Player Connection",
            default_reasoning=(
                "Provider confirmed no server-side errors on their end and attributed the launch failure to the player's "
                "local connection/browser environment."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Please find the provider's update below regarding the reported game launch issue.\n\n"
                "They have checked the issue on their end and confirmed that no issues were identified on their side. "
                "As the player appears to be experiencing connection-related issues, we kindly recommend performing standard "
                "troubleshooting steps (such as clearing the browser cache and cookies, restarting the browser, or trying a "
                "different browser/network) and attempting to access the game again.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Always check if launch succeeded for other players of the same operator to corroborate isolated client connectivity.",
            default_where_sits="Operator",
            default_stage="Resolved",
            sort_order=160,
        ),
        # 17. Game Launch — Suspended Player Account
        Scenario(
            code="LCH-SUSPENDED",
            title="Game Launch — Suspended Player Account",
            category="Launch",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            default_escalated_to="",
            default_issue_summary="Game Launch Failure — Suspended Account",
            default_reasoning=(
                "Launch logs for Player [Player ID] show session initialization failed because the player account "
                "is currently flagged as suspended."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "Upon reviewing the logs for the reported game launch failure (Player [Player ID]), we observed that the session "
                "could not be initialized because the associated player account is currently flagged as suspended.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Confirm the suspension status in Backoffice Player Overview / launchGame logs before replying.",
            default_where_sits="Operator",
            default_stage="Resolved",
            sort_order=170,
        ),
        # 18. Game Launch — Geo-Restriction / Regional Check
        Scenario(
            code="LCH-GEO-CHECK",
            title="Game Launch — Regional / Geo-Restriction Check",
            category="Launch",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Game Launch Geo-Restriction Check ([Region])",
            default_reasoning=(
                "Tested [Game] launch under the reported conditions for [Region] via VPN / testing environment "
                "and confirmed actual accessibility status."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We tested the reported games ([Game]) under the described conditions from [Region]. "
                "During our verification, [Verification Result — e.g., the titles loaded normally with no domain blocks / the titles are unavailable due to an active regional restriction].\n\n"
                "If specific players continue to experience difficulties, please share their Player IDs, ISP details, and any "
                "error screenshots so we can investigate further.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Use authorized VPN / testing credentials only. Remember to record exact region/country tested.",
            default_where_sits="Provider",
            default_stage="Resolved",
            sort_order=180,
        ),
        # 19. First Reply — Request Missing Info (Step 0)
        Scenario(
            code="GEN-FIRST-REPLY",
            title="First Reply — Request Missing Info (Step 0)",
            category="General",
            starred=True,
            default_case_state="In Progress",
            default_actions_taken="Waiting on operator",
            default_escalated_to="",
            default_issue_summary="Initial Triage — Missing Investigation References",
            default_reasoning="Acknowledged operator report and requested missing identifiers needed to start log investigation.",
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for letting us know. I understand this affects your players, and I'm looking into it now.\n\n"
                "To investigate quickly, could you please send me: [Missing Details — e.g., the game name and ID, a player/round/session reference, the exact time and time zone, and any error message or screenshot]?\n\n"
                "I'll update you as soon as I have findings.\n\n"
                "Best regards."
            ),
            runbook_tip="Ask for all missing details ONCE in a single clear message. Having at least one of Player/Round/Session ID is usually enough to start.",
            default_where_sits="Unclear",
            default_stage="Waiting Operator",
            default_why_unresolved="Waiting on operator",
            default_next_action="Wait for the operator answer",
            default_priority="Low",
            sort_order=190,
        ),
        # 20. Whitelisting / Production IP Addresses
        Scenario(
            code="GEN-WHITELIST-IPS",
            title="Whitelisting / Production IP Addresses Request",
            category="General",
            starred=False,
            default_case_state="Closed",
            default_actions_taken="Information only",
            default_escalated_to="",
            default_issue_summary="Production IP Whitelisting Request",
            default_reasoning="Provided Games Valley's official production IP addresses for operator firewall/whitelisting configuration.",
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "Please find our production IP addresses below for your configuration:\n"
                "* 3.69.67.23\n"
                "* 18.198.6.26\n"
                "* 3.113.109.139\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip="Standard approved production IPs for Games Valley whitelisting.",
            default_where_sits="Unclear",
            default_stage="Resolved",
            sort_order=200,
        ),
        # 21. Internal Escalation (Platform / BackOffice / Expired Logs)
        Scenario(
            code="ESC-INTERNAL",
            title="Internal Escalation (Platform / BackOffice / Complex Issue)",
            category="Escalation",
            starred=False,
            default_case_state="In Progress",
            default_actions_taken="Escalated",
            default_escalated_to="Internal Team (Alex / Genimir / Pedro)",
            default_issue_summary="Internal Escalation — Technical Review Required",
            default_reasoning=(
                "Initial L1 checks completed. Issue requires specialized internal access / configuration review "
                "outside L1 support scope; escalated to Internal Team."
            ),
            response_template=(
                "Hello, Team,\n\n"
                "Thank you for reaching out.\n\n"
                "We have reviewed the initial details and escalated this case to our internal technical team for further "
                "investigation. We will keep you updated as soon as we have any news.\n\n"
                "Please let us know if you need any further assistance!\n\n"
                "Best regards."
            ),
            runbook_tip=(
                "Use the Escalation Template (Template 3) with Summary, Impact, Evidence, Checks done, Actions taken, and Request "
                "when messaging the internal team."
            ),
            default_where_sits="Games Valley",
            default_stage="Internal",
            default_why_unresolved="Waiting on internal team",
            default_next_action="Reach out to someone on the internal team again after 24 hours without a response",
            default_priority="Normal",
            sort_order=210,
        ),
    ]


def get_diagnostic_items() -> list[DiagnosticItem]:
    """Interactive log diagnosis items mapped directly from the 3 PDF Runbooks."""
    return [
        # ── Game Round Issues ──
        DiagnosticItem(
            id="GR-01",
            playbook="Game Round Issues",
            symptom="First wager timed out, retry failed with Insufficient Funds (round stays open)",
            probable_side="Operator Side",
            tag="Open Round / Wallet Flow",
            next_steps=[
                "Open Support Dashboard -> Search Game Round -> Transaction Details.",
                "Capture ONLY Operator Request & Operator Response screenshots for both wager attempts.",
                "Record Round ID, Player ID, and UTC timestamp.",
                "Check if the same timeout + insufficient funds pattern occurred on other rounds.",
            ],
            escalation_rule="Always escalate if balance discrepancy remains unresolved or affects multiple players.",
            suggested_scenario_code="RND-OPEN-ISF",
        ),
        DiagnosticItem(
            id="GR-02",
            playbook="Game Round Issues",
            symptom="Round has a wager accepted, but no result transaction ever arrived",
            probable_side="Provider Side",
            tag="Missing Result",
            next_steps=[
                "Confirm wager Operator Response and Provider Response are both ACCEPT.",
                "Check if a result call arrived later or is still pending on provider side.",
                "Collect Round ID, Internal Player ID, Game, amounts/currency, and UTC time.",
                "Escalate to the game provider with transaction evidence.",
            ],
            escalation_rule="Money is involved. Escalate to provider or internal team; never promise a balance correction.",
            suggested_scenario_code="RND-ESC-PROV",
        ),
        DiagnosticItem(
            id="GR-03",
            playbook="Game Round Issues",
            symptom="Operator Response is REJECT or no response / took very long (timeout)",
            probable_side="Operator Side",
            tag="Operator Wallet Error",
            next_steps=[
                "Read the exact error code / reject reason returned in Operator Response.",
                "Check whether it is one round or a pattern across multiple rounds/players.",
                "Share ONLY Operator Request & Operator Response evidence with the operator.",
            ],
            escalation_rule="If multiple rounds fail across an operator, alert the internal operations team.",
            suggested_scenario_code="RND-BAL-MULTIWAGER",
        ),
        DiagnosticItem(
            id="GR-04",
            playbook="Game Round Issues",
            symptom="Operator Request differs from Provider Request (different amount, currency, or player)",
            probable_side="Games Valley Side",
            tag="Platform Relay Issue",
            next_steps=[
                "Compare Provider Request JSON against Operator Request JSON field by field.",
                "Capture both payloads, Round ID, Transaction ID, and exact UTC timestamp.",
                "Escalate immediately to Internal Team (Alex / Genimir / Pedro) using Escalation Template.",
            ],
            escalation_rule="Always escalate platform discrepancies internally. Do not share Provider Request with the operator.",
            suggested_scenario_code="ESC-INTERNAL",
        ),
        DiagnosticItem(
            id="GR-05",
            playbook="Game Round Issues",
            symptom="Everything accepted, but player balance or amounts differ (money discrepancy)",
            probable_side="Unclear / Escalate",
            tag="Money / Balance Discrepancy",
            next_steps=[
                "Document chronological wager, retry, rollback, and result payloads.",
                "Verify currency, round GGR, wager, result, and rollback amounts in Games Rounds table.",
                "Share Operator Request/Response breakdown with operator AND escalate balance discrepancies.",
            ],
            escalation_rule="RUNBOOK RULE: Money is involved — ALWAYS escalate balance discrepancies.",
            suggested_scenario_code="RND-BAL-MULTIWAGER",
        ),
        DiagnosticItem(
            id="GR-06",
            playbook="Game Round Issues",
            symptom="Rollback transaction is present on the round",
            probable_side="Operator Side",
            tag="Rollback / Refund",
            next_steps=[
                "Inspect all 4 items on both the original wager and the rollback transaction.",
                "Check if timeouts caused the provider to cancel the round and issue a rollback.",
                "Verify whether the rollback itself completed (ACCEPT). If rollback failed, escalate immediately.",
            ],
            escalation_rule="Escalate immediately if rollbacks are not completing.",
            suggested_scenario_code="RND-ROLLBACK-TO",
        ),
        # ── Game Launch Issues ──
        DiagnosticItem(
            id="GL-01",
            playbook="Game Launch Issues",
            symptom="Nothing found in Search Game Launch (after checking UTC time, filters & env)",
            probable_side="Operator Side",
            tag="Request Never Reached GV",
            next_steps=[
                "Double-check time conversion (Backoffice uses local time zone, convert client UTC time).",
                "Test searching by Account ID, Username, and Session ID with Show Errors off.",
                "Confirm with operator that their launch request actually reached our endpoint.",
            ],
            escalation_rule="Ask operator for exact request payload, timestamp with timezone, and error screenshot.",
            suggested_scenario_code="GEN-FIRST-REPLY",
        ),
        DiagnosticItem(
            id="GL-02",
            playbook="Game Launch Issues",
            symptom="launchGame looks OK, but getAccount shows an error in Operator Response",
            probable_side="Operator Side",
            tag="Player Auth / getAccount",
            next_steps=[
                "Open Launch Requests view -> inspect getAccount -> Operator Response tab.",
                "Check for suspended account flag, invalid token, or transient authentication snag.",
                "Test whether the same game launches for another player of this operator.",
            ],
            escalation_rule="If suspended account, inform operator directly; if isolated snag, ask them to retry.",
            suggested_scenario_code="LCH-AUTH-SNAG",
        ),
        DiagnosticItem(
            id="GL-03",
            playbook="Game Launch Issues",
            symptom="Provider Response returns error (game unavailable, decommissioned, or currency unsupported)",
            probable_side="Provider Side",
            tag="Provider Launch Error",
            next_steps=[
                "Check Teams channels and provider emails for scheduled maintenance or outage.",
                "Check if the same game launches for other operators and if other games from this provider work.",
                "Check whether >= 3 operators are affected simultaneously (General Issue threshold!).",
            ],
            escalation_rule="Escalate as General Issue if >= 3 operators or games are affected at the same time.",
            suggested_scenario_code="LCH-UNAVAILABLE",
        ),
        DiagnosticItem(
            id="GL-04",
            playbook="Game Launch Issues",
            symptom="Provider Response is SUCCESS, but Operator Response is ERROR (or Provider Request differs)",
            probable_side="Games Valley Side",
            tag="GV Platform Error",
            next_steps=[
                "Compare Operator Request -> Provider Request -> Provider Response -> Operator Response.",
                "Collect Session ID, Request ID, Operator, Game ID, and UTC timestamp.",
                "Escalate to Internal Team (Alex / Genimir / Pedro) with full tab evidence.",
            ],
            escalation_rule="Always escalate GV-side errors internally; never guess or make production changes.",
            suggested_scenario_code="ESC-INTERNAL",
        ),
        DiagnosticItem(
            id="GL-05",
            playbook="Game Launch Issues",
            symptom="Everything looks successful in logs, but player still cannot load the game",
            probable_side="Unclear / Escalate",
            tag="Geo-Restriction / Client Network",
            next_steps=[
                "Check getAccount completion and ask operator what the player sees (screenshot + geo-location).",
                "Test launching the game from the reported region using authorized VPN/test credentials.",
                "Check if country is geo-restricted or blocked on ISP/browser side.",
            ],
            escalation_rule="Escalate if cause remains unclear after Step 1-7 checks.",
            suggested_scenario_code="LCH-GEO-CHECK",
        ),
        # ── Game Round Check Request ──
        DiagnosticItem(
            id="RC-01",
            playbook="Game Round Check Request",
            symptom="Operator asks for round details / hand history (all transactions show ACCEPT)",
            probable_side="Operator Side",
            tag="Standard Round Check",
            next_steps=[
                "Verify Round ID, Player ID, Game, amounts, and currency match the operator's request.",
                "Verify ALL Operator Responses show ACCEPT (if any failed/rejected, switch to Game Round Issues!).",
                "Share ONLY Operator Request, Operator Response, and Round History visuals (if available).",
            ],
            escalation_rule="NEVER include Provider Request, Provider Response, or Full Log in screenshots/files sent to operator.",
            suggested_scenario_code="RND-DETAILS",
        ),
        DiagnosticItem(
            id="RC-02",
            playbook="Game Round Check Request",
            symptom="Operator suspects fraud / legitimacy check on Evolution (30-day net win < 5,000 USD/EUR)",
            probable_side="Operator Side",
            tag="Evolution 5k Rule (Below)",
            next_steps=[
                "Check Player Overview in Backoffice for 30-day cumulative net win.",
                "Confirm provider is Evolution (or an Evolution brand) and net win is under 5,000 USD/EUR.",
                "Do NOT escalate to Evolution; inform operator of Evolution Risk Team's 5,000 threshold.",
            ],
            escalation_rule="Do not escalate under 5,000 for Evolution. Never state or imply the player committed fraud.",
            suggested_scenario_code="FRD-EVO-UNDER5K",
        ),
        DiagnosticItem(
            id="RC-03",
            playbook="Game Round Check Request",
            symptom="Operator suspects fraud / legitimacy check (Evolution >= 5,000 OR any other provider)",
            probable_side="Provider Side",
            tag="Fraud Escalation",
            next_steps=[
                "Gather Operator/Casino name, Game, Round ID, Internal Player ID, UTC time, amounts/currency, and reason.",
                "Escalate directly to the game provider (internal escalation can include provider items).",
                "Inform operator that the case was escalated and we will update when we hear back.",
            ],
            escalation_rule="Do NOT say the player committed fraud and do NOT promise an outcome or timeline.",
            suggested_scenario_code="FRD-EVO-OVER5K",
        ),
        DiagnosticItem(
            id="RC-04",
            playbook="Game Round Check Request",
            symptom="Opposite betting check on Baccarat, Bac Bo, Dragon Tiger, Top Card, or Super Andar Bahar (Evolution)",
            probable_side="Provider Side",
            tag="Excluded Opposite Betting",
            next_steps=[
                "Confirm the title is one of Evolution's 6 excluded opposite-betting games.",
                "Inform the operator that Evolution Risk Team does not perform manual checks on these titles.",
                "Direct them to Evolution BackOffice -> Opposite Betting Search tool.",
            ],
            escalation_rule="No provider escalation needed for excluded Evolution opposite betting titles.",
            suggested_scenario_code="FRD-OPPBET-EXCL",
        ),
    ]


def get_glossary_entries() -> list[GlossaryEntry]:
    """Complete searchable glossary from Company Glossary.pdf."""
    return [
        # The Business
        GlossaryEntry("Aggregator", "The Business", "A company that gives operators access to games from many providers through one integration. Games Valley is an aggregator. Other aggregators, such as Groove, can also be a route for us to get a provider's games."),
        GlossaryEntry("B2B (business to business)", "The Business", "Selling to other companies. Games Valley sells to operators, not to players."),
        GlossaryEntry("B2C (business to consumer)", "The Business", "Selling directly to the public. Operators (casinos) are B2C: they serve the players."),
        GlossaryEntry("Bet / stake (Wager)", "The Business", "The money a player puts into a round. In our systems the bet is called wager."),
        GlossaryEntry("Bet limits", "The Business", "The minimum and maximum a player can bet in a game. They can differ between skins."),
        GlossaryEntry("Bet step", "The Business", "The fixed bet amounts a player can choose between the minimum and maximum bet (e.g., 0.50 -> 1.00 -> 2.00 -> 5.00 EUR)."),
        GlossaryEntry("Bonus", "The Business", "Extra value the operator gives a player, such as free spins or bonus money. Bonuses have their own rules, set by the provider and operator."),
        GlossaryEntry("Casino", "The Business", "The operator's website or app where players play. Often used to mean the operator."),
        GlossaryEntry("Free spins / free rounds", "The Business", "Rounds a player plays without paying from their own balance, usually given as a bonus directly by the operator or by the game mechanics."),
        GlossaryEntry("GGR (gross gaming revenue)", "The Business", "Money bet minus money paid out to players, over a period. A negative GGR on a round means the player won more than they bet."),
        GlossaryEntry("iGaming", "The Business", "Online gambling in general: casino games, sports betting, and similar."),
        GlossaryEntry("Licensed / unlicensed operator", "The Business", "A licensed operator holds a gambling licence for the market it serves. An unlicensed operator does not. Games Valley uses different routes and game groups for each."),
        GlossaryEntry("Operator", "The Business", "The company that runs the casino and the player accounts. Holds the player's balance and decides whether a wager or result is accepted. Also called client or casino."),
        GlossaryEntry("Payout / win (Result)", "The Business", "The money paid to the player at the end of a round. In our systems this is the result (can be 0 on a losing round)."),
        GlossaryEntry("Player", "The Business", "The end user who plays the games on the operator's casino. Not our direct customer."),
        GlossaryEntry("Provider", "The Business", "The studio that makes the game and runs its logic and results (e.g., Evolution, Ezugi, Pragmatic). Also called game provider or studio."),
        GlossaryEntry("RTP (Return to Player)", "The Business", "Theoretical percentage of wagered money returned to players over the long run (e.g., 96% RTP). Not a promise for a single round; can vary by skin."),
        # Products and Games
        GlossaryEntry("Buy feature / Feature buy", "Products & Games", "A feature that lets the player pay to go straight into a game's bonus round. Some markets do not allow it."),
        GlossaryEntry("Crash game", "Products & Games", "A game where a multiplier keeps growing until it crashes, and the player must cash out before that happens (e.g., Aviator)."),
        GlossaryEntry("Demo mode", "Products & Games", "Playing a game with no real money involved."),
        GlossaryEntry("Game show", "Products & Games", "A live casino game run by a presenter, built around a wheel, cards, or similar."),
        GlossaryEntry("Hit frequency", "Products & Games", "How often a game pays any win, as a percentage of rounds."),
        GlossaryEntry("Instant game", "Products & Games", "A game with very short, simple rounds, such as crash games."),
        GlossaryEntry("Jackpot", "Products & Games", "A large prize that a game can pay out, sometimes shared across many players or casinos."),
        GlossaryEntry("Live casino", "Products & Games", "Games run in real time with a human dealer, streamed to the player."),
        GlossaryEntry("Max win", "Products & Games", "The most a game can pay in one round, usually shown as a multiple of the bet."),
        GlossaryEntry("Max exposure", "Products & Games", "The hard cap maximum amount of money that can be paid in one round, taking precedence over max win multipliers."),
        GlossaryEntry("Paylines / ways to win", "Products & Games", "The patterns of symbols that count as a win in a slot."),
        GlossaryEntry("Reels", "Products & Games", "The columns of symbols that spin in a slot."),
        GlossaryEntry("Slot", "Products & Games", "A game of spinning reels, the most common casino game type."),
        GlossaryEntry("Table game", "Products & Games", "A casino game played against the house, such as blackjack, roulette, and baccarat."),
        GlossaryEntry("Volatility", "Products & Games", "How often and how big a game's wins are. High volatility means rarer but larger wins."),
        # Platform and Tools
        GlossaryEntry("Direct (route)", "Platform & Tools", "A route where we get the provider's games straight from the provider, with no other aggregator in between."),
        GlossaryEntry("Game Groups", "Platform & Tools", "Groups of games from a specific provider assigned to an operator (e.g., Big Time Gaming DPG unlicensed vs GV licensed)."),
        GlossaryEntry("Internal Player ID", "Platform & Tools", "The player ID we send to the providers. ALWAYS use this ID when communicating with the provider."),
        GlossaryEntry("Player ID", "Platform & Tools", "The player ID the operators send to us. ALWAYS use this ID when communicating with the operator."),
        GlossaryEntry("Skin", "Platform & Tools", "An existing Game Group using the same games with slightly different bet steps/limits or RTP (e.g., Evolution Skin 1 Small Limits, Skin 2 Extra Small, Skin 3 Medium)."),
        GlossaryEntry("Route", "Platform & Tools", "Where we get a provider's games from: Direct or via another aggregator (Groove, Novaplay, Lucky Streak) for legal or commercial reasons."),
        GlossaryEntry("Rollback", "Platform & Tools", "A transaction reversing a previous wager/transaction (refund), typically triggered after timeouts or canceled rounds."),
        GlossaryEntry("getAccount", "Platform & Tools", "Separate player authentication request during game launch where the provider asks us (and we ask the operator) to verify the player."),
        # Internal Codes
        GlossaryEntry("DPG", "Internal Codes", "Route used for grey market / unlicensed operators."),
        GlossaryEntry("Tech Valley / GV", "Internal Codes", "Route used for licensed operators / regulated markets."),
    ]
