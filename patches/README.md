# Upstream patches

These directories have separate license terms. Keep this file, the notices and the relevant license texts with any redistribution. The first lines of each diff describe the local change and the date recorded in the source history. When distributing an applied tree, mark every changed source file with a prominent modification notice and preserve upstream notices.

| Directory | Target | License |
|---|---|---|
| legacy, python, experimental | [librealsense 2.50.0](https://github.com/realsenseai/librealsense/tree/v2.50.0), with legacy patch 0006 also used on [2.58.4](https://github.com/realsenseai/librealsense/tree/v2.58.4) | [Apache-2.0](../LICENSES/Apache-2.0.txt) |
| usbipd | [usbipd-win 5.3.0](https://github.com/dorssel/usbipd-win/tree/aa3db8b82c4cb5071fd31bc54211606c70886912) | [GPL-3.0-only](../LICENSES/GPL-3.0-only.txt) |

## SDK attribution

Copyright (c) 2015, 2017, 2018, 2019, 2020 Intel Corporation. All Rights Reserved. The 2.58.4 ROS reader also credits Copyright (c) 2019-24 RealSense, Inc. All Rights Reserved. Earlier reference code for loopback is documented in [ADR 007](../docs/adr-007-firmware-loopback.md). The new t265-loopback.h file is introduced by patch 0008.

Preserve the version-specific notices for [2.25.0](../LICENSES/librealsense-2.25.0-NOTICE.txt), [2.50.0](../LICENSES/librealsense-2.50.0-NOTICE.txt) and [2.58.4](../LICENSES/librealsense-2.58.4-NOTICE.txt), and the [RealSense copyright statement](../LICENSES/RealSense-copyright.txt). These notices cover optional components in the upstream SDK. The full SDK and device firmware are absent from this archive.

## USB/IP diagnostic attribution

The separate [diagnostic](usbipd/README.md) changes five upstream files. The original headers identify Frans van Dorsselaer (2020 for ConnectedClient.cs and Server.cs, 2021 for RestartingDevice.cs, 2022 for CommandHandlersServer.cs, 2025 for DriverDetails.cs) and Microsoft Corporation (ConnectedClient.cs). All five carry SPDX-License-Identifier GPL-3.0-only. The diagnostic patch is provided under that license without warranty. Keep the corresponding source available as required if distributing a compiled variant. The core Python library does not link this diagnostic.
