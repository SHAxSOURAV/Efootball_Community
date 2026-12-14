from src.mail.base_email_temp import esc, render_email_layout


def giveaway_winner_email_temp(data: dict) -> str:
    """Winner notification email template using shared Efootball Community layout."""
    name = esc(data.get("name", "Player"))
    title = esc(data.get("giveawayTitle", "Giveaway"))
    prize = esc(data.get("prizeSummary", "Prize"))
    ticket = esc(data.get("winningTicket", "-"))
    claim_hours = esc(data.get("claimHours", 72))

    body_html = f"""
      <p style="margin:0 0 14px 0;font-size:15px;line-height:1.6;color:#111111;">
        Hi <strong>{name}</strong>,
      </p>
      <p style="margin:0 0 18px 0;font-size:15px;line-height:1.6;color:#4B5563;">
        Your ticket <strong>#{ticket}</strong> was selected as a winner for <strong>{title}</strong>.
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:18px 0;">
        <tr>
          <td style="background-color:#F4F5F7;border-radius:14px;padding:18px 20px;">
            <div style="font-size:11px;font-weight:700;letter-spacing:1.1px;text-transform:uppercase;color:#63666B;margin-bottom:6px;">
              Prize Summary
            </div>
            <div style="font-size:16px;font-weight:700;color:#111111;margin-bottom:10px;">
              {prize}
            </div>
            <div style="font-size:13px;color:#63666B;">
              Please open the Efootball app, go to the <strong>Giveaway</strong> tab, and confirm your receiving eFootball ID within <strong>{claim_hours} hours</strong>. An admin has also opened a direct chat with you.
            </div>
          </td>
        </tr>
      </table>
      <p style="margin:18px 0 0 0;font-size:13px;line-height:1.5;color:#63666B;">
        If you do not confirm within {claim_hours} hours, the prize may be forfeited and redrawn.
      </p>
    """
    return render_email_layout(
        badge_text="Giveaway Winner",
        title="You Won a Giveaway",
        body_html=body_html,
    )
