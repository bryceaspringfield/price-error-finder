#!/bin/bash
#SBATCH -J prices_verify
#SBATCH --nice=10000
#SBATCH -c 1
#SBATCH --mem=1175M
#SBATCH -t 55
#SBATCH -o /home/baspring/projects/independent/price_errors/.temp/logs/verify.out
#SBATCH --open-mode=append
D=/home/baspring/projects/independent/price_errors
echo "== $(date '+%F %T') job $SLURM_JOB_ID on $(hostname)"
if [ -e "$D/10_deals/output/STOP" ]; then
  echo "STOP file present; no resubmit"
else
  n=$(squeue -h -u "$USER" -n prices_verify -t PD | wc -l)
  [ -n "${SIDE_DAILY:-}" ] || { [ "$n" -eq 0 ] && bash /home/baspring/.claude/skills/efficiency/autosub.sh --parsable --begin=$(date -d "tomorrow 07:00" +%FT%T) "$D/20_verify/code/verify.sbatch"; }
fi
timeout 35m /home/baspring/.conda/envs/followup/bin/python -u "$D/20_verify/code/verify.py"
timeout 12m /home/baspring/.conda/envs/browser/bin/python -u "$D/20_verify/code/verify_browser.py" --limit 60
PATH=$HOME/.local/bin:$PATH flock "$D/10_deals/output/export.lock" python3 "$D/10_deals/code/export_site.py"
