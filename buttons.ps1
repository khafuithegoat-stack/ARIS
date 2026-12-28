# ARIS buttons helper: asks Windows (UI Automation, built in) what is in a window, and presses or fills one item.
# One JSON request per line in, one JSON reply per line out. Started and stopped by buttons.py. No mouse, no keys.
$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $utf8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
# The first call has to come from compiled code: only then does .NET load its translator for classic Windows controls
# (older apps, "Save as" boxes). Called from PowerShell itself, those show up as blank panes.
Add-Type -ReferencedAssemblies UIAutomationClient, UIAutomationTypes, WindowsBase -TypeDefinition @'
using System.Windows.Automation;
public static class ArisWarm { public static void Up() { AutomationElement.RootElement.FindFirst(TreeScope.Children, Condition.TrueCondition); } }
'@
[ArisWarm]::Up()
$A = [System.Windows.Automation.AutomationElement]
$C = [System.Windows.Automation.ControlType]
$desc = [System.Windows.Automation.TreeScope]::Descendants
$props = @{
  name = $A::NameProperty; type = $A::ControlTypeProperty; on = $A::IsEnabledProperty; off = $A::IsOffscreenProperty
  secret = $A::IsPasswordProperty; key = $A::AcceleratorKeyProperty; id = $A::AutomationIdProperty
  invoke = $A::IsInvokePatternAvailableProperty; toggle = $A::IsTogglePatternAvailableProperty
  select = $A::IsSelectionItemPatternAvailableProperty; expand = $A::IsExpandCollapsePatternAvailableProperty
  value = $A::IsValuePatternAvailableProperty
}
$ValuePat = [System.Windows.Automation.ValuePattern]; $TogglePat = [System.Windows.Automation.TogglePattern]; $SelectPat = [System.Windows.Automation.SelectionItemPattern]
$kinds = @{}
foreach ($k in 'Button','SplitButton','Hyperlink','Edit','Document','ComboBox','CheckBox','RadioButton','MenuItem','TabItem','ListItem','TreeItem','DataItem','Text') { $kinds[$C::$k.Id] = $k }
$conds = $kinds.Keys | ForEach-Object { New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $C::LookupById($_)) }
$want = New-Object System.Windows.Automation.OrCondition([System.Windows.Automation.Condition[]]$conds)
$isDoc = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $C::Document)
$cache = New-Object System.Windows.Automation.CacheRequest
foreach ($p in $props.Values) { $cache.Add($p) }
$cache.Add($ValuePat::ValueProperty); $cache.Add($TogglePat::ToggleStateProperty); $cache.Add($SelectPat::IsSelectedProperty)
$els = @{}

function Get-Items($root, $page, $seen, $out) {
  $scope = $cache.Activate()
  try { $found = $root.FindAll($desc, $want) } finally { $scope.Dispose() }
  foreach ($e in $found) {
    if ($out.Count -ge 1500) { return }
    $rid = $e.GetRuntimeId() -join '.'
    if ($seen.ContainsKey($rid)) { continue }
    $seen[$rid] = 1
    $kind = $kinds[$e.GetCachedPropertyValue($props.type).Id]
    $secret = [bool]$e.GetCachedPropertyValue($props.secret)
    $value = ''
    if (-not $secret -and $kind -in 'Edit','ComboBox','Document' -and $e.GetCachedPropertyValue($props.value)) { $value = [string]$e.GetCachedPropertyValue($ValuePat::ValueProperty) }
    $state = ''
    if ($kind -eq 'CheckBox' -and $e.GetCachedPropertyValue($props.toggle)) { $state = [string]$e.GetCachedPropertyValue($TogglePat::ToggleStateProperty) }
    elseif ($kind -in 'RadioButton','TabItem','ListItem' -and $e.GetCachedPropertyValue($props.select) -and $e.GetCachedPropertyValue($SelectPat::IsSelectedProperty)) { $state = 'Selected' }
    $n = $out.Count
    $els[$n] = $e
    $out.Add(@{ i = $n; kind = $kind; name = [string]$e.GetCachedPropertyValue($props.name); on = [bool]$e.GetCachedPropertyValue($props.on)
      off = [bool]$e.GetCachedPropertyValue($props.off); secret = $secret; key = [string]$e.GetCachedPropertyValue($props.key); page = $page
      value = $value.Substring(0, [Math]::Min(300, $value.Length)); state = $state }) | Out-Null
  }
}

function Get-Same($r) {
  # the same item, still there, still called the same: the owner may have taken minutes to approve
  $e = $els[[int]$r.i]
  if (-not $e) { throw 'that item is not on the current list' }
  try { $now = $e.Current.Name } catch { throw 'that item is gone; read the window again' }
  if ($now -cne [string]$r.name) { throw 'that item has changed; read the window again' }
  if (-not $e.Current.IsEnabled) { throw 'that item is greyed out' }
  if ($e.Current.IsPassword) { throw 'that is a password box' }
  return $e
}

function Get-Pattern($e, $p) { $x = $null; if ($e.TryGetCurrentPattern($p, [ref]$x)) { return $x }; return $null }

while ($null -ne ($line = [Console]::In.ReadLine())) {
  $reply = @{ ok = $true }
  try {
    $r = $line | ConvertFrom-Json
    switch ($r.op) {
      'list' {
        $els.Clear(); $seen = @{}; $out = New-Object System.Collections.ArrayList; $url = ''
        $win = $A::FromHandle([IntPtr][long]$r.hwnd)
        foreach ($d in $win.FindAll($desc, $isDoc)) {
          $dv = Get-Pattern $d $ValuePat::Pattern
          if ($dv -and $dv.Current.Value -match '^[a-z-]+:') { if (-not $url) { $url = [string]$dv.Current.Value }; Get-Items $d $true $seen $out }
        }
        Get-Items $win $false $seen $out
        $reply.url = $url; $reply.items = @($out)
      }
      'press' {
        $e = Get-Same $r; $kind = $kinds[$e.Current.ControlType.Id]; $how = ''
        $order = switch -Regex ($kind) { '^(ListItem|TabItem|RadioButton|TreeItem|DataItem)$' { 'select','invoke','expand' } '^CheckBox$' { 'toggle','invoke' }
          '^(MenuItem|ComboBox)$' { 'expand','invoke' } default { 'invoke','toggle','expand','select' } }
        foreach ($o in $order) {
          if ($o -eq 'invoke' -and ($p = Get-Pattern $e ([System.Windows.Automation.InvokePattern]::Pattern))) { $p.Invoke(); $how = 'pressed'; break }
          if ($o -eq 'toggle' -and ($p = Get-Pattern $e $TogglePat::Pattern)) { $p.Toggle(); $how = 'switched ' + $p.Current.ToggleState; break }
          if ($o -eq 'select' -and ($p = Get-Pattern $e $SelectPat::Pattern)) { $p.Select(); $how = 'selected'; break }
          if ($o -eq 'expand' -and ($p = Get-Pattern $e ([System.Windows.Automation.ExpandCollapsePattern]::Pattern))) {
            $st = [string]$p.Current.ExpandCollapseState
            if ($st -eq 'LeafNode') { continue }
            if ($st -eq 'Expanded') { $p.Collapse(); $how = 'closed' } else { $p.Expand(); $how = 'opened' }
            break
          }
        }
        $reply.how = $how
      }
      'fill' {
        $e = Get-Same $r; $p = Get-Pattern $e $ValuePat::Pattern; $reply.how = ''
        if ($p -and -not $p.Current.IsReadOnly -and $e.Current.ControlType.Id -ne $C::Document.Id) {
          $old = [string]$p.Current.Value
          if (($old.Length -gt 200 -or $old.Contains("`n")) -and -not $r.replace) { $reply.how = 'has_text' }
          else {
            try { $p.SetValue([string]$r.text) } catch { }
            Start-Sleep -Milliseconds 200
            $now = [string]$p.Current.Value
            if (($now -replace "`r`n", "`n") -eq ([string]$r.text -replace "`r`n", "`n")) { $reply.how = 'filled' }
            elseif ($now -and $now -ne $old) { $reply.how = 'other' }
            elseif ($old) { throw "the box didn't accept the text, and it still holds what was there before" }
          }
        }
      }
      'focus' {
        $e = Get-Same $r; $e.SetFocus(); Start-Sleep -Milliseconds 150
        $reply.focused = [bool]$e.Current.HasKeyboardFocus
      }
    }
  } catch { $x = $_.Exception; while ($x.InnerException) { $x = $x.InnerException }; $reply = @{ ok = $false; error = [string]$x.Message } }
  [Console]::Out.WriteLine(($reply | ConvertTo-Json -Compress -Depth 4)); [Console]::Out.Flush()
}
