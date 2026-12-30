"""The two ready-made emails a program sends: registration success and payment
success. Placeholders are filled in routers/public.py (_render_template):
{{logo_url}} {{org_name}} {{customer_name}} {{event_title}} {{event_date}}
{{event_place}} {{reg_id}} {{amount}} {{tran_id}} {{payment_method}}
{{helpline}} {{verify_url}} {{registration_details}} (every form field)."""


def _card(*, accent: str, soft: str, status: str, lead: str, extra: str = "") -> str:
    return f"""
<!doctype html>
<html lang="bn">
  <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
  <body style="margin:0;background:#eef2f7;padding:18px 8px;font-family:'Noto Sans Bengali','Hind Siliguri',Arial,sans-serif;color:#0f172a">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
                 style="max-width:500px;background:#ffffff;border:1px solid #dfe5ee;border-radius:14px;overflow:hidden">
            <!-- header: logo · organisation · program -->
            <tr>
              <td style="background:{accent};padding:14px 18px">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td width="46" valign="middle">
                      <img src="{{{{logo_url}}}}" width="40" height="40" alt="{{{{org_name}}}}"
                           style="display:block;width:40px;height:40px;border-radius:50%;background:#ffffff;border:2px solid #ffffff">
                    </td>
                    <td valign="middle" style="padding-left:10px">
                      <div style="font-size:11px;font-weight:bold;letter-spacing:.6px;text-transform:uppercase;color:#e2e8f0">{{{{org_name}}}}</div>
                      <div style="font-size:16px;font-weight:bold;line-height:1.3;color:#ffffff">{{{{event_title}}}}</div>
                      <div style="font-size:12px;line-height:1.5;color:#f1f5f9">📅 {{{{event_date}}}} &nbsp;·&nbsp; 📍 {{{{event_place}}}}</div>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <!-- status -->
            <tr>
              <td style="padding:16px 18px 4px">
                <span style="display:inline-block;background:{soft};color:{accent};font-size:13px;font-weight:bold;padding:5px 12px;border-radius:999px">✓ {status}</span>
                <p style="margin:10px 0 0;color:#475569;font-size:13.5px;line-height:1.65">প্রিয় <b style="color:#0f172a">{{{{customer_name}}}}</b>, {lead}</p>
                {extra}
              </td>
            </tr>
            <!-- registration id + verify -->
            <tr>
              <td style="padding:12px 18px 4px">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f6f8fb;border:1px solid #e3e8ef;border-radius:10px">
                  <tr>
                    <td style="padding:10px 12px">
                      <div style="font-size:10.5px;color:#64748b;letter-spacing:.4px">রেজিস্ট্রেশন আইডি</div>
                      <div style="font-size:17px;font-weight:bold;color:#0f172a;font-family:'Courier New',monospace">{{{{reg_id}}}}</div>
                    </td>
                    <td align="right" style="padding:10px 12px">
                      <a href="{{{{verify_url}}}}" style="display:inline-block;background:{accent};color:#ffffff;text-decoration:none;font-size:12.5px;font-weight:bold;padding:8px 14px;border-radius:999px">✓ যাচাই করুন</a>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <!-- details -->
            <tr>
              <td style="padding:10px 18px 2px">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="font-size:13px">
                  {{{{registration_details}}}}
                </table>
              </td>
            </tr>
            <!-- footer -->
            <tr>
              <td style="padding:10px 18px 16px">
                <p style="margin:0;padding-top:10px;border-top:1px solid #eef1f5;color:#64748b;font-size:12px;line-height:1.6">
                  প্রোগ্রামের দিন এই ইমেইল বা রেজিস্ট্রেশন আইডি সাথে রাখুন। হেল্পলাইন: <b style="color:#0f172a">{{{{helpline}}}}</b>
                </p>
                <p style="margin:8px 0 0;text-align:center;color:#94a3b8;font-size:11px">{{{{org_name}}}}</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
""".strip()


DEFAULT_REGISTRATION_EMAIL_SUBJECT = "রেজিস্ট্রেশন সফল হয়েছে — {{event_title}}"

DEFAULT_REGISTRATION_EMAIL_HTML = _card(
    accent="#15803d",
    soft="#e7f7ee",
    status="রেজিস্ট্রেশন সফল হয়েছে",
    lead="আপনার রেজিস্ট্রেশন সফলভাবে গৃহীত হয়েছে। নিচে বিস্তারিত দেওয়া হলো।",
)

DEFAULT_PAYMENT_EMAIL_SUBJECT = "পেমেন্ট সফল হয়েছে — {{event_title}}"

DEFAULT_PAYMENT_EMAIL_HTML = _card(
    accent="#1d4ed8",
    soft="#e8efff",
    status="পেমেন্ট সফল হয়েছে",
    lead="আপনার পেমেন্ট সফলভাবে গৃহীত হয়েছে এবং রেজিস্ট্রেশন নিশ্চিত হয়েছে।",
    extra=(
        '<table role="presentation" cellspacing="0" cellpadding="0" style="margin-top:10px"><tr>'
        '<td style="font-size:24px;font-weight:bold;color:#1d4ed8;padding-right:12px">৳{{amount}}</td>'
        '<td style="font-size:12px;color:#64748b;line-height:1.5">ট্রানজ্যাকশন আইডি: <b style="color:#0f172a">{{tran_id}}</b>'
        '<br>মাধ্যম: <b style="color:#0f172a">{{payment_method}}</b></td>'
        '</tr></table>'
    ),
)

BUILTIN_TEMPLATES = [
    {"key": "registration", "name": "রেজিস্ট্রেশন সফল (ডিফল্ট)",
     "subject": DEFAULT_REGISTRATION_EMAIL_SUBJECT, "html_body": DEFAULT_REGISTRATION_EMAIL_HTML},
    {"key": "payment", "name": "পেমেন্ট সফল (ডিফল্ট)",
     "subject": DEFAULT_PAYMENT_EMAIL_SUBJECT, "html_body": DEFAULT_PAYMENT_EMAIL_HTML},
]
