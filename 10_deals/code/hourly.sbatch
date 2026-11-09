#!/bin/bash
#SBATCH -J prices_hourly
#SBATCH -c 1
#SBATCH --mem=1G
#SBATCH -t 20
#SBATCH -o /home/baspring/projects/independent/price_errors/.temp/logs/hourly.out
#SBATCH --open-mode=append
# One check, then the next run queued an hour later; serial by design, since each run's digest gap reads the previous run's send time.
D=/home/baspring/projects/independent/price_errors
echo "== $(date '+%F %T') job $SLURM_JOB_ID on $(hostname)"
python3 "$D/10_deals/code/check.py" "$@"
PATH=$HOME/.local/bin:$PATH python3 "$D/10_deals/code/export_site.py"  # republish the public site
[ -e "$D/10_deals/output/STOP" ] && { echo "STOP file present; no resubmit"; exit 0; }
n=$(squeue -h -u "$USER" -n prices_hourly -t PD | wc -l)
[ "$n" -eq 0 ] && bash /home/baspring/.claude/skills/efficiency/autosub.sh --parsable --begin=now+60minutes "$D/10_deals/code/hourly.sbatch"
