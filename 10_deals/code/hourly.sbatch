#!/bin/bash
# daily at 07:00 ET since 2026-11-23 (Bryce: side projects run daily; was every hour): each run held a core at 1% busy
#SBATCH -J prices_hourly
#SBATCH --nice=10000
#SBATCH -c 1
#SBATCH --mem=512M
#SBATCH -t 10
#SBATCH -o /home/baspring/projects/independent/price_errors/.temp/logs/hourly.out
#SBATCH --open-mode=append
# Each run first queues the next run an hour later, so a crash, timeout, or lost node in this run leaves the hourly updates going.
# Runs are serial by design, since each run's digest gap reads the previous run's send time.
D=/home/baspring/projects/independent/price_errors
echo "== $(date '+%F %T') job $SLURM_JOB_ID on $(hostname)"
if [ -e "$D/10_deals/output/STOP" ]; then
  echo "STOP file present; no resubmit"
else
  n=$(squeue -h -u "$USER" -n prices_hourly -t PD | wc -l)
  [ -n "${SIDE_DAILY:-}" ] || { [ "$n" -eq 0 ] && bash /home/baspring/.claude/skills/efficiency/autosub.sh --parsable --begin=$(date -d "tomorrow 07:00" +%FT%T) "$D/10_deals/code/hourly.sbatch"; }
fi
python3 "$D/10_deals/code/check.py" "$@"
PATH=$HOME/.local/bin:$PATH flock "$D/10_deals/output/export.lock" python3 "$D/10_deals/code/export_site.py"  # republish the public site (one export at a time with prices_verify)
