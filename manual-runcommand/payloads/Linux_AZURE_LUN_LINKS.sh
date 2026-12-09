#!/bin/bash
set -e
echo 'LUCIDITY_BEGIN_AZURE_LUN_LINKS'
for link in /dev/disk/azure/scsi*/lun* /dev/disk/azure/root /dev/disk/azure/resource; do [ ! -L "$link" ] || printf "%s|%s\n" "$link" "$(readlink -f "$link")"; done
echo 'LUCIDITY_END_AZURE_LUN_LINKS'
