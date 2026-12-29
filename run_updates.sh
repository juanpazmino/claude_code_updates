#!/bin/bash
# Claude Code Daily Digest - Runner Script
# Schedule with: crontab -e → 0 8 * * * /path/to/Claude\ Code\ Updates/run_updates.sh

export PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.npm-global/bin"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$SCRIPT_DIR/updates.log"
VENV="$SCRIPT_DIR/.venv/bin/activate"

# One run at a time, so subscribers never get two emails: the script relaunches itself
# holding a lock. macOS frees it when the run ends, even after a crash. 75 = lock taken.
if [ -z "$DIGEST_LOCKED" ]; then
    DIGEST_LOCKED=1 /usr/bin/lockf -k -s -t 0 "$SCRIPT_DIR/.run-lock.log" /bin/bash "$SCRIPT_DIR/run_updates.sh"
    STATUS=$?
    [ "$STATUS" -eq 75 ] && echo "$(date): Another run is in progress — this one does nothing" >> "$LOG_FILE"
    exit "$STATUS"
fi

echo "$(date): Starting Claude Code Daily Digest" >> "$LOG_FILE"

source "$VENV"
cd "$SCRIPT_DIR"

# The chat must never show a link outside the archive. If that test fails, stop
# before generating: nothing is archived, so today's news is still new next run.
node dev/test_links.mjs 2>&1 | tee -a "$LOG_FILE"
if [ "${PIPESTATUS[0]}" -ne 0 ]; then
    echo "$(date): Link test failed — nothing generated or deployed" >> "$LOG_FILE"
    python generate_digest.py --alert-link-test 2>&1 | tee -a "$LOG_FILE"
    python send_email.py --failed 2>&1 | tee -a "$LOG_FILE"
    echo "---" >> "$LOG_FILE"
    exit 0
fi

python generate_digest.py 2>&1 | tee -a "$LOG_FILE"
# PIPESTATUS[0] is python's exit code (plain $? would be tee's).
STATUS=${PIPESTATUS[0]}

# 3 = quiet day (sources answered, nothing new): no deploy, the site keeps
# yesterday's digest, subscribers get the short "you're up to date" email.
if [ "$STATUS" -eq 3 ]; then
    echo "$(date): Quiet day — no deploy, sending quiet email" >> "$LOG_FILE"
    python send_email.py --quiet 2>&1 | tee -a "$LOG_FILE"
    echo "$(date): Finished" >> "$LOG_FILE"
    echo "---" >> "$LOG_FILE"
    exit 0
fi

# Stop if generation failed or a source went silent: no empty site, and
# subscribers get the "No digest today" notice (generate_digest.py alerted the owner).
if [ "$STATUS" -ne 0 ]; then
    echo "$(date): No digest generated — no deploy, sending the notice" >> "$LOG_FILE"
    python send_email.py --failed 2>&1 | tee -a "$LOG_FILE"
    echo "---" >> "$LOG_FILE"
    exit 0
fi

echo "$(date): Deploying to Vercel" >> "$LOG_FILE"
npx vercel deploy --prod --yes --scope juan-pazmino-bs-projects 2>&1 | tee -a "$LOG_FILE"

echo "$(date): Sending email to Buttondown subscribers" >> "$LOG_FILE"
python send_email.py 2>&1 | tee -a "$LOG_FILE"

echo "$(date): Finished" >> "$LOG_FILE"
echo "---" >> "$LOG_FILE"
