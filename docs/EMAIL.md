# E-mail (shortage notices)

The **shortage-notifier** CronJob sends a real e-mail, over SMTP, to every student whose attendance is below the
minimum. The e-mail contains a course-wise table. Every attempt is stored in the `notifications` table
(sent / failed / skipped) and shown on **Dashboard -> Mail inbox** and **Attendance**.

## Two modes (`smtp_mode` in `ansible/group_vars/all.yml`)

| Mode | What happens | Use it for |
|---|---|---|
| `mailhog` (default) | An in-cluster **MailHog** pod accepts the e-mails and keeps them. The dashboard's **Mail inbox** page shows exactly what each student would receive. Nothing leaves the cluster. | Demos, the viva, testing |
| `external` | The e-mails go to a real SMTP server (Gmail, college server, SendGrid ...). | Real use |

## Using a real SMTP server (Gmail example)

1. Google Account -> Security -> turn on **2-Step Verification**, then **App passwords** -> create one (16 characters).
2. Put the credentials in an encrypted file:
   ```bash
   cd ansible
   cp secrets.yml.example secrets.yml          # edit smtp_user and smtp_password
   ansible-vault encrypt secrets.yml
   ```
3. **First test with yourself as the only recipient** (so no student is e-mailed by accident):
   ```bash
   ansible-playbook site.yml --ask-vault-pass \
     -e smtp_mode=external -e smtp_host=smtp.gmail.com -e smtp_port=587 -e smtp_tls=starttls \
     -e smtp_test_recipient=you@gmail.com
   ```
4. Dashboard -> **Mail inbox** -> *Send test e-mail*. It runs as a Job (`smtp-test`). Then run **shortage-notifier** from Schedules.
5. When happy, drop `smtp_test_recipient` and make sure the `students.email` column holds real addresses
   (Dashboard -> Attendance -> pencil icon next to each e-mail).

Other servers: port 465 -> `smtp_tls=ssl`; a server without TLS -> `smtp_tls=none`.

## Safety rules built in
* `smtp_test_recipient` redirects **every** notice to one address and prefixes the subject with `[TEST for <USN>]`.
* In `external` mode, addresses on reserved demo domains (`example.edu`, `example.com` ...) are **skipped**, never sent.
* One notice per student per day. Re-running the task never sends duplicates.
* A student without an address is recorded as `skipped`, not an error.

## How failures are handled (the exit-code contract)

| Situation | Exit code | Kubernetes does |
|---|---|---|
| SMTP server unreachable, timeout, hang-up | **1** | retries the pod with back-off (backoffLimit 4). Students already notified are skipped on the retry. |
| Wrong password, host not set, TLS handshake failure | **42** | `podFailurePolicy` fails the Job at once. Retrying a wrong password is pointless (and could lock the account). |
| One recipient refused (bad address) | 0 | that notice is recorded `failed`, the rest continue |

Demo switches (Run a task -> Shortage notifier): *Simulated SMTP outage probability = 1* shows retries;
*Simulate missing credentials = Yes* shows the exit-42 fast fail.

## Where to look
* Dashboard -> **Mail inbox** (MailHog messages + delivery log), **Attendance** (notices panel)
* `kubectl logs -n kubechron -l kubechron/task=shortage-notifier -c task --tail=30`
* `kubectl exec -n kubechron postgres-0 -- psql -U kubechron -d kubechron -c "select student_id,status,to_email,error from notifications order by id desc limit 10;"`
