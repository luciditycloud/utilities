#!/bin/bash
set -e
echo 'LUCIDITY_BEGIN_OS_VERSION'
cat /etc/os-release 2>/dev/null; lsb_release -a 2>/dev/null||true
echo 'LUCIDITY_END_OS_VERSION'
