#!/bin/bash
set -e
echo 'LUCIDITY_BEGIN_BTRFS_DEVICE_USAGE'
if command -v btrfs >/dev/null 2>&1; then
  df --output=target|tail -n +2|while IFS= read -r part; do [ -z "$part" ]||echo "$part|$(sudo -n btrfs device usage -b "$part" 2>&1)"; done
else echo 'BTRFS_NOT_INSTALLED'; fi
echo 'LUCIDITY_END_BTRFS_DEVICE_USAGE'
