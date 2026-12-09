#!/bin/bash
set -e
echo 'LUCIDITY_BEGIN_FILESYSTEM_UTILIZATION'
df -k --output=target,source,avail,size,used
echo 'LUCIDITY_END_FILESYSTEM_UTILIZATION'
