# First-boot gate: the flashed image carries the whole configuration, but not the data. Everything that reads or
# writes ultra's migrated state stays off (skipped, not failed) until the operator has copied it and created the
# marker (MIGRATION.md, step 8):
#   sudo touch /var/lib/odroid-n2plus/data-restored
# Without it a Compose stack would start on an empty or half-copied /home/ultra (Home Assistant and Postgres on
# partial files, Transmission rewriting a copied settings.json, the fail-safe timers "repairing" a stack that is
# not there, a nightly backup of an empty home), and the home-lan DHCP/DNS would serve from a fresh checkout instead
# of the Armbian config with its static leases. The marker lives on the eMMC, so after the cutover every boot
# starts everything as usual. The condition is checked only when a unit starts: deleting the marker parks nothing
# that already runs. To park a running board, follow MIGRATION.md, step 8, Rollback: remove the marker, stop the
# watchdogs, then the stacks, check `docker ps`, reboot.
#
# Not gated, because they do no harm on an empty home or need no data: sshd, networkd, docker.service itself,
# tailscaled (no node state: waits for login or fails), cloudflared (no token until the
# sops secret decrypts), caddy-mextner (no Caddyfile), the GitHub runner (own token condition), kodi (on demand),
# glances, bluetooth, ha-soil-moisture, ha-core-update-notice (own condition: ~/.env).
{
  config,
  lib,
  options,
  ...
}:

let
  marker = "/var/lib/odroid-n2plus/data-restored";
  gated = [
    "ha-compose"
    "ha-host-actions"
    "ha-mdns"
    "ha-fail-safe"
    "ha-dataplicity-watchdog"
    "ha-resource-check"
    "home-lan"
    "printops"
    "printops-backup"
    "router-discover"
    "router-inventory-update"
    "router-scan"
    "tasks-backup-pull"
    "tasks-backup-drill"
    "transmission"
    "transmission-setup"
    "homelab-backup"
    "homelab-backup-check"
    "homelab-backup-drill"
    # clones ~/.files into the home and runs its installer at every boot: it must not race the restore's rsync
    # (and its checkout cannot fast-forward over files that rsync laid over a fresh clone)
    "dotfiles"
  ];
in
{
  config = lib.mkMerge [
    {
      systemd.services = lib.genAttrs gated (_: {
        unitConfig.ConditionPathExists = marker;
      });

      systemd.tmpfiles.rules = [ "d /var/lib/odroid-n2plus 0755 root root -" ];

      # genAttrs would silently create an empty stub for a name that another module renamed or dropped, and the
      # renamed unit would then run ungated on a half-copied home; a later override of the condition would drop the
      # marker just as silently.
      assertions = map (name: {
        assertion =
          let
            unit = config.systemd.services.${name};
          in
          (unit.serviceConfig ? ExecStart || unit.script != "") && unit.unitConfig.ConditionPathExists or null == marker;
        message = "modules/cutover-gate.nix: `${name}` is gated but no module defines that service (renamed or removed?), or something overrides its ConditionPathExists.";
      }) gated;
    }
    # The units of the home LAN's DHCP/DNS node (../../home-lan/nixos/node.nix) wait for the same marker: they take
    # it from services.homeLan.gate. Set only where that module is part of the system.
    (lib.optionalAttrs (options.services ? homeLan) {
      services.homeLan.gate = marker;
    })
  ];
}
