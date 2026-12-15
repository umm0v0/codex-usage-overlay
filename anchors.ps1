Add-Type -AssemblyName UIAutomationClient
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$a=[Windows.Automation.AutomationElement]
$cache=[Windows.Automation.CacheRequest]::new()
foreach($prop in @($a::NameProperty,$a::BoundingRectangleProperty,$a::ControlTypeProperty,$a::ClassNameProperty)){$cache.Add($prop)}
$cond=[Windows.Automation.OrCondition]::new(
 [Windows.Automation.PropertyCondition]::new($a::ControlTypeProperty,[Windows.Automation.ControlType]::Document),
 [Windows.Automation.PropertyCondition]::new($a::ControlTypeProperty,[Windows.Automation.ControlType]::Text),
 [Windows.Automation.PropertyCondition]::new($a::ControlTypeProperty,[Windows.Automation.ControlType]::Button),
 [Windows.Automation.PropertyCondition]::new($a::ControlTypeProperty,[Windows.Automation.ControlType]::Edit))
$ownerProcess=if($env:USAGE_PARENT){Get-Process -Id $env:USAGE_PARENT -ErrorAction SilentlyContinue}
if($env:USAGE_HWND){
 $h=[IntPtr]::new([long]$env:USAGE_HWND)
}else{
 $win=Get-Process ChatGPT | Where-Object {$_.MainWindowHandle -ne 0 -and $_.Path -like '*OpenAI.Codex*'} | Select-Object -First 1
 if(!$win){exit}
 $h=$win.MainWindowHandle
}
while((!$ownerProcess -or !$ownerProcess.HasExited) -and (!$win -or !$win.HasExited)){
 try{
 $root=$a::FromHandle($h)
 $result=[Collections.Generic.List[object]]::new()
 $gotDocument=$false
 $watch=[Collections.Generic.List[object]]::new()
 $context=$cache.Activate()
 try{$nodes=$root.FindAll([Windows.Automation.TreeScope]::Descendants,$cond)}finally{$context.Dispose()}
 foreach($node in $nodes){
  $v=$node.Cached
  $b=$v.BoundingRectangle
  if($b.IsEmpty){continue}
  $name=$v.Name
  if($v.ControlType -eq [Windows.Automation.ControlType]::Document){
   if(!$gotDocument -and $name){$result.Add(@('@title',$name));$gotDocument=$true}
   continue
  }
  if($v.ClassName -like 'ProseMirror*'){$name='@input'}
  elseif($v.ControlType -eq [Windows.Automation.ControlType]::Text){
   if(!$name){continue}
   $name=':'+ $name.Substring(0,[Math]::Min(100,$name.Length))
  }elseif($name -notin @('更多操作','复制','朗读','添加文件等内容','复制消息')){continue}
  $result.Add(@($name,$b.X,$b.Y,$b.Width,$b.Height))
  if($name -eq '更多操作' -and $b.IntersectsWith($root.Current.BoundingRectangle)){
   $watch.Add($node)
  }
  if($name -eq '添加文件等内容'){break}
 }
 [Console]::WriteLine((ConvertTo-Json -InputObject @($h.ToInt64(),$result) -Depth 5 -Compress))
 }catch{[Console]::WriteLine('[]')}
 if($env:USAGE_ONCE){break}
 # Check just the visible action buttons between full UIA snapshots.
 if(!$watch.Count){Start-Sleep -Milliseconds 300;continue}
 for($step=0;$step -lt 7;$step++){
  Start-Sleep -Milliseconds 40
  $moved=$false
  foreach($button in $watch){
   try{$moved=!$button.Cached.BoundingRectangle.Equals($button.Current.BoundingRectangle)}
   catch{$moved=$true}
   if($moved){break}
  }
  if($moved){[Console]::WriteLine('moving');break}
 }
}
