#!/bin/bash
#SBATCH -J prices_grid_probe
#SBATCH --nice=10000
#SBATCH -c 2
#SBATCH --mem=2G
#SBATCH -t 00:14:00
#SBATCH -o /home/baspring/projects/independent/price_errors/.temp/logs/grid_probe_%j.out
cd /home/baspring/projects/independent/price_errors
/home/baspring/.conda/envs/followup/bin/python -u 20_verify/code/grid_probe.py
