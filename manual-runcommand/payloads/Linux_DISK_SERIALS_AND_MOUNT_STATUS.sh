#!/bin/bash
set -e
echo 'LUCIDITY_BEGIN_DISK_SERIALS_AND_MOUNT_STATUS'
for disk in $(lsblk -dn -o NAME,TYPE | awk '$2=="disk"{print $1}'); do
  disk_id=$(udevadm info --query=property --name="/dev/$disk" 2>/dev/null|grep '^ID_SERIAL_SHORT='||true)
  mounted=$(awk -v d="/dev/$disk" '$1~"^"d{n++}END{print n+0}' /proc/mounts)
  echo "$disk|$disk_id|$mounted"
done
echo 'LUCIDITY_END_DISK_SERIALS_AND_MOUNT_STATUS'
