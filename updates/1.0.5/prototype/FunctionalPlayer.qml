import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import VideoStudio 1.0
ApplicationWindow {
 id: win
 flags: Qt.Window | Qt.FramelessWindowHint
 width: Math.min(1536, Screen.desktopAvailableWidth - 24); height: Math.min(864, Screen.desktopAvailableHeight - 64); visible: !fromSuite
 minimumWidth: fromSuite ? 0 : 960; minimumHeight: fromSuite ? 0 : 540
 title: "AudioStudio — Video Studio"
 color: win.bg
 font.family: "Jost"
 palette.window: win.bg
 palette.windowText: win.ink
 palette.button: win.panel
 palette.buttonText: win.ink
 palette.base: win.panel
 palette.text: win.ink
 palette.highlight: win.silver
 palette.highlightedText: win.bg
 property bool light: Qt.application.arguments.indexOf("--suite-light") >= 0
 property color bg: light ? "#EFF1F3" : "#15191C"
 property color panel: light ? "#FFFFFF" : "#20242A"
 property color line: light ? "#D5DADF" : "#363D43"
 property color ink: light ? "#26323A" : "#F1F3F5"
 property color muted: light ? "#56636F" : "#A7B0B9"
 property color silver: light ? "#5C7189" : "#B0BAC6"
 property color rail: light ? "#BDC5CE" : "#505A65"
 property color activeFill: light ? "#E3E9EF" : "#303A45"
 property bool fromSuite: Qt.application.arguments.indexOf("--suite-parent") >= 0
 property bool playlistVisible: false
 property bool fullMode: false
 property bool wasMaximized: false
 function toggleFull() {
  if(fromSuite) { fullMode=!fullMode; if(fullMode) player.revealControls(); return }
  if(fullMode) { fullMode=false; if(wasMaximized) showMaximized(); else showNormal() }
  else { wasMaximized=visibility===Window.Maximized; fullMode=true; player.revealControls(); showFullScreen() }
 }
 Shortcut { sequence: "Escape"; enabled: win.fullMode; onActivated: win.toggleFull() }
 Shortcut { sequence: "F11"; onActivated: win.toggleFull() }
 Dialog { id: infoDialog; title: "Informazioni su Video Studio"; modal: true; anchors.centerIn: parent; width: Math.min(480,win.width-40); standardButtons: Dialog.Close
  palette.window: win.panel; palette.windowText: win.ink; palette.button: win.panel; palette.buttonText: win.ink
  contentItem: Column { spacing: 16; BrandMark { anchors.horizontalCenter: parent.horizontalCenter; width: 72; height: 72 } Label { width: parent.width; wrapMode: Text.WordWrap; color: win.ink; text: "Video Studio — 1.0.0\n\nLettore multimediale per Windows.\n\nComponenti: Qt 6 / Qt Quick, libmpv, FFmpeg e FFprobe.\n\nLe licenze dei componenti sono disponibili nella cartella licenses del pacchetto." } }
 }
 DropArea { anchors.fill: parent; z: 100
  onEntered: function(drag) { if(!drag.hasUrls) drag.accepted=false }
  onDropped: function(drop) { if(drop.hasUrls && drop.urls.length>0) { playback.openMultiple(drop.urls); drop.acceptProposedAction() } }
 }
 property bool demoMode: false
 property string currentName: "Nessun video selezionato"
 FileDialog { id: picker; title: "Apri video"; fileMode: FileDialog.OpenFiles; onAccepted: playback.openMultiple(selectedFiles) }
 FolderDialog { id: folderPicker; title: "Apri cartella"; onAccepted: playback.openFolder(selectedFolder) }
 property int selectedDemo: 0
 function timeLabel(seconds) { var n=Math.max(0,Math.floor(seconds)); var clock=String(Math.floor(n/60)%60).padStart(2,"0")+":"+String(n%60).padStart(2,"0"); return n>=3600 ? String(Math.floor(n/3600)).padStart(2,"0")+":"+clock : clock }
 component IconButton: AbstractButton {
  id: b
  property string kind: "play"
  property bool round: false
  property bool accent: false
  property bool outlined: false
  property bool selected: false
  property bool overlay: false
  property string caption: ""
  width: 40; height: 40
  opacity: enabled ? 1 : 0.38
  ToolTip.visible: hovered && caption.length>0
  ToolTip.text: caption
  background: Rectangle {
   radius: b.round ? width/2 : 7
   color: b.overlay ? "#B020242A" : b.selected || b.hovered ? win.activeFill : "transparent"
   border.width: b.round ? 2 : b.outlined ? 1 : 0
   border.color: b.overlay ? "#D8E0E7" : b.accent || b.selected ? win.silver : win.line
  }
  onKindChanged: glyphCanvas.requestPaint()
  contentItem: Canvas {
   id: glyphCanvas
   onWidthChanged: requestPaint()
   onHeightChanged: requestPaint()
   Connections { target: win; function onLightChanged() { glyphCanvas.requestPaint() } }
   onPaint: {
    var c=getContext("2d"); c.reset(); c.translate(width/2,height/2); c.scale(Math.min(width,height)/42,Math.min(width,height)/42)
    c.strokeStyle=b.overlay?"#F1F3F5":b.accent||b.selected?win.silver:win.ink; c.fillStyle=c.strokeStyle; c.lineWidth=1.6; c.lineCap="round"; c.lineJoin="round"
    function line(x,y,a,d){c.beginPath();c.moveTo(x,y);c.lineTo(a,d);c.stroke()}
    function tri(x,d){c.beginPath();c.moveTo(x,-7);c.lineTo(x+d*12,0);c.lineTo(x,7);c.closePath();c.fill()}
    switch(b.kind){
    case "file":c.strokeRect(-7,-10,14,20);line(-3,-3,3,-3);line(-3,2,3,2);break;
    case "folder":c.beginPath();c.moveTo(-11,8);c.lineTo(-11,-8);c.lineTo(-3,-8);c.lineTo(0,-4);c.lineTo(11,-4);c.lineTo(11,8);c.closePath();c.stroke();break;
    case "recent":c.beginPath();c.arc(0,0,9,0,Math.PI*2);c.stroke();line(0,-5,0,0);line(0,0,5,3);break;
    case "info":c.beginPath();c.arc(0,0,9,0,Math.PI*2);c.stroke();line(0,-1,0,5);line(0,-5,0,-5);break;
    case "minimize":line(-8,0,8,0);break;
    case "maximize":c.strokeRect(-7,-7,14,14);break;
    case "close":line(-7,-7,7,7);line(-7,7,7,-7);break;
    case "play":tri(-5,1);break;
    case "pause":c.fillRect(-6,-8,4,16);c.fillRect(2,-8,4,16);break;
    case "stop":c.fillRect(-6,-6,12,12);break;
    case "prev":line(-9,-8,-9,8);tri(6,-1);break;
    case "next":line(9,-8,9,8);tri(-6,1);break;
    case "left":line(4,-8,-4,0);line(-4,0,4,8);break;
    case "right":line(-4,-8,4,0);line(4,0,-4,8);break;
    case "back":case "forward":
     var d=b.kind==="back"?1:-1;c.save();c.scale(d,1);c.beginPath();c.arc(0,0,9,-Math.PI*0.9,Math.PI*0.85);c.stroke();line(-8,-4,-8,-10);line(-8,-4,-2,-4);c.restore();break;
    case "home":line(-11,-1,0,-10);line(0,-10,11,-1);c.beginPath();c.moveTo(-8,-3);c.lineTo(-8,10);c.lineTo(-2,10);c.lineTo(-2,3);c.lineTo(3,3);c.lineTo(3,10);c.lineTo(8,10);c.lineTo(8,-3);c.stroke();break;
    case "settings":c.beginPath();for(var j=0;j<32;j++){var r=j%4===0||j%4===3?8:11;var a=j*Math.PI/16;if(j===0)c.moveTo(Math.cos(a)*r,Math.sin(a)*r);else c.lineTo(Math.cos(a)*r,Math.sin(a)*r)}c.closePath();c.stroke();c.beginPath();c.arc(0,0,4,0,Math.PI*2);c.stroke();break;
    case "full":for(var x of [-1,1])for(var y of [-1,1]){line(x*10,y*10,x*5,y*10);line(x*10,y*10,x*10,y*5)}break;
    case "list":for(var i=-7;i<=7;i+=7){line(-4,i,8,i);line(-10,i,-9,i)}c.beginPath();c.moveTo(6,1);c.lineTo(12,5);c.lineTo(6,9);c.closePath();c.fill();break;
    case "volume":c.beginPath();c.moveTo(-11,-4);c.lineTo(-6,-4);c.lineTo(0,-9);c.lineTo(0,9);c.lineTo(-6,4);c.lineTo(-11,4);c.closePath();c.stroke();for(var r of [7,11]){c.beginPath();c.arc(-1,0,r,-0.75,0.75);c.stroke()}break;
    }
   }
  }
 }
 component StudioMenuItem: MenuItem {
  id: menuEntry
  implicitHeight: 34
  implicitWidth: 220
  width: settingsMenu.availableWidth
  padding: 0
  contentItem: Text { text: menuEntry.text; color: menuEntry.highlighted ? win.bg : win.ink; opacity: menuEntry.enabled ? 1 : 0.45; font.pixelSize: 13; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignLeft; leftPadding: 12; rightPadding: 12; elide: Text.ElideRight }
  background: Rectangle { radius: 4; color: menuEntry.highlighted ? win.silver : "transparent" }
 }
 component BrandMark: Item {
  Canvas { id: brandCanvas; anchors.fill: parent; onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
   Connections { target: win; function onLightChanged() { brandCanvas.requestPaint() } }
   onPaint: { var c=getContext("2d"); c.reset(); c.scale(width/40,height/40); c.strokeStyle=win.silver; c.lineWidth=2.4; c.lineCap="round"; var bars=[6,15,27,36,23,14,5]; for(var i=0;i<bars.length;i++){c.beginPath();c.moveTo(4+i*5.2,20-bars[i]/2);c.lineTo(4+i*5.2,20+bars[i]/2);c.stroke()} }
  }
 }
 Rectangle {
  id: header; visible: !win.fullMode; anchors.top: parent.top; width: parent.width; height: win.fullMode ? 0 : (win.fromSuite ? 46 : 70); color: win.bg
  Item { id: titlebar; width: parent.width; height: win.fromSuite ? 0 : 24; visible: !win.fromSuite
   DragHandler { target: null; onActiveChanged: if(active) win.startSystemMove() }
   TapHandler { onDoubleTapped: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized() }
   Row { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; spacing: 5
    IconButton { kind: "minimize"; width: 34; height: 24; onClicked: win.showMinimized() }
    IconButton { kind: "maximize"; width: 34; height: 24; onClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized() }
    IconButton { kind: "close"; width: 34; height: 24; onClicked: win.close() }
   }
  }
  Row { x: 19; anchors.top: titlebar.bottom; height: 46; spacing: 13
   BrandMark { width: 25; height: 25; anchors.verticalCenter: parent.verticalCenter }
   Rectangle { width: 1; height: 30; color: win.line; anchors.verticalCenter: parent.verticalCenter }
   Text { text: "AudioStudio"; color: win.ink; font.pixelSize: 17; anchors.verticalCenter: parent.verticalCenter }
   Rectangle { width: 1; height: 30; color: win.line; anchors.verticalCenter: parent.verticalCenter }
   Text { text: "Video Studio"; color: win.muted; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
   Rectangle { width: 1; height: 30; color: win.line; visible: win.fromSuite; anchors.verticalCenter: parent.verticalCenter }
   IconButton { kind: "home"; width: 32; height: 32; accent: true; visible: win.fromSuite; caption: "Torna alla Home"; anchors.verticalCenter: parent.verticalCenter; onClicked: Qt.quit() }
  }
  Row { anchors.right: parent.right; anchors.rightMargin: 14; anchors.top: titlebar.bottom; height: 46; spacing: 8
   Button { id: openFile; text: "Apri file"; width: 100; height: 32; anchors.verticalCenter: parent.verticalCenter; onClicked: picker.open()
    background: Rectangle { radius: 7; color: openFile.hovered?win.activeFill:"transparent"; border.color: win.silver }
    contentItem: Row { spacing: 4; IconButton { kind: "folder"; accent: true; width: 26; height: 28; enabled: false; opacity: 1 } Text { text: openFile.text; color: win.ink; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter } }
   }
   Rectangle { width: 1; height: 32; color: win.line; anchors.verticalCenter: parent.verticalCenter }
   IconButton { kind: "list"; width: 32; height: 32; outlined: true; selected: win.playlistVisible; caption: win.playlistVisible?"Nascondi playlist":"Mostra playlist"; anchors.verticalCenter: parent.verticalCenter; onClicked: win.playlistVisible=!win.playlistVisible }
   IconButton { id: settingsButton; kind: "settings"; width: 32; height: 32; outlined: true; caption: "Impostazioni"; anchors.verticalCenter: parent.verticalCenter; onClicked: settingsMenu.open()
    Menu { id: settingsMenu; parent: settingsButton; width: 236; x: settingsButton.width-width; y: settingsButton.height+6; margins: 8; padding: 5; popupType: Popup.Item
     background: Rectangle { color: win.panel; border.color: win.line; radius: 6 }
     StudioMenuItem { text: "Apri cartella"; onTriggered: folderPicker.open() }
     StudioMenuItem { text: win.light ? "Tema scuro" : "Tema chiaro"; onTriggered: win.light=!win.light }
     StudioMenuItem { text: "Interrompi riproduzione"; enabled: playback.currentIndex>=0; onTriggered: playback.stop() }
     StudioMenuItem { text: "Informazioni"; onTriggered: infoDialog.open() }
    }
   }
  }
  Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: win.line }
 }
 Rectangle {
  id: player; anchors.left: parent.left; anchors.leftMargin: 0; anchors.top: header.bottom; anchors.topMargin: win.fullMode ? 0 : 6; anchors.bottom: parent.bottom; anchors.bottomMargin: 0; anchors.right: win.playlistVisible && !win.fullMode ? playlist.left : parent.right; anchors.rightMargin: 0
  property bool controlsShown: true
  property point lastPointer: Qt.point(-1,-1)
  function trackPointer(p) { if(p.x !== lastPointer.x || p.y !== lastPointer.y) { lastPointer=p; revealControls() } }
  function revealControls() { controlsShown=true; hideControls.restart() }
  Timer { id: hideControls; interval: 3000; repeat: false; onTriggered: { if (timeline.pressed || volumeSlider.pressed) restart(); else player.controlsShown=false } }
  HoverHandler { id: fullscreenPointer; onPointChanged: if(win.fullMode && point.position !== undefined) player.trackPointer(point.position) }
  radius: 0; color: "#050505"; clip: true
  Rectangle {
   id: video
   property bool arrowsShown: true
   Timer { id: hideArrows; interval: 3000; running: true; repeat: false; onTriggered: video.arrowsShown = false }
   HoverHandler { enabled: !win.fullMode; onPointChanged: { video.arrowsShown = true; hideArrows.restart() } onHoveredChanged: { if (hovered) { video.arrowsShown = true; hideArrows.restart() } } }
   anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.topMargin: 0; anchors.bottom: win.fullMode ? parent.bottom : transport.top; color: "#050505"
   PlaybackSurface { id: playback; anchors.fill: parent }
   Column { anchors.centerIn: parent; spacing: 14; visible: playback.currentIndex<0
    Text { anchors.horizontalCenter: parent.horizontalCenter; color: "#B0BAC6"; font.pixelSize: 16; text: "Nessun video selezionato" }
    Button {
     id: emptyOpen; anchors.horizontalCenter: parent.horizontalCenter; width: 104; height: 32; text: "Apri file"; onClicked: picker.open()
     background: Rectangle { radius: 5; color: emptyOpen.hovered || emptyOpen.down ? "#B0BAC6" : "#20242A"; border.color: "#B0BAC6" }
     contentItem: Text { text: emptyOpen.text; color: emptyOpen.hovered || emptyOpen.down ? "#15191C" : "#F1F3F5"; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
    }
   }
   Text { anchors.top: parent.top; anchors.topMargin: 16; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width-80; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: "#F1F3F5"; text: playback.error; visible: playback.error.length>0 }
   TapHandler { onDoubleTapped: win.toggleFull() }
   IconButton { kind: "left"; onClicked: playback.previous(); round: true; overlay: true; opacity: enabled ? (hovered ? 1 : 0.58) : 0; enabled: (win.fullMode ? player.controlsShown : video.arrowsShown) && playback.currentIndex > 0; Behavior on opacity { NumberAnimation { duration: 180 } } width: 44; height: width; anchors.left: parent.left; anchors.leftMargin: 24; anchors.verticalCenter: parent.verticalCenter }
   IconButton { kind: "right"; onClicked: playback.next(); round: true; overlay: true; opacity: enabled ? (hovered ? 1 : 0.58) : 0; enabled: (win.fullMode ? player.controlsShown : video.arrowsShown) && playback.currentIndex>=0 && playback.currentIndex+1 < playback.files.length; Behavior on opacity { NumberAnimation { duration: 180 } } width: 44; height: width; anchors.right: parent.right; anchors.rightMargin: 24; anchors.verticalCenter: parent.verticalCenter }
  }
  Item {
   id: transport; objectName: "transport"; visible: !win.fullMode || player.controlsShown; anchors.bottom: parent.bottom; width: parent.width; height: player.width<780 ? 98 : 64; z: 5
   Rectangle { anchors.fill: parent; color: win.bg }
   Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: win.line }
   property bool narrow: width<780
   Row {
    id: mediaProgress; anchors.left: parent.left; anchors.leftMargin: 16; width: transport.narrow ? parent.width-28 : Math.max(0, controls.x-28); y: transport.narrow ? 3 : (parent.height-height)/2; height: 36; spacing: 12
    Text { width: Math.max(0,Math.min(170,mediaProgress.width*0.29)); text: playback.currentName || "Nessun video"; elide: Text.ElideMiddle; color: win.ink; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
    Rectangle { width: 1; height: 26; color: win.line; anchors.verticalCenter: parent.verticalCenter }
    Text { id: timeText; text: win.timeLabel(timeline.pressed?timeline.pendingPosition:playback.position)+" / "+win.timeLabel(playback.duration); color: win.muted; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
    Slider { id: timeline; width: Math.max(20,mediaProgress.width-3*mediaProgress.spacing-timeText.width-Math.min(170,mediaProgress.width*0.29)-1); height: 36; padding: 0; from: 0; to: Math.max(0,playback.duration); enabled: playback.duration>0; live: true; stepSize: 1; snapMode: Slider.NoSnap; wheelEnabled: true
     property real pendingPosition: 0
     Binding { target: timeline; property: "value"; value: playback.position; when: !timeline.pressed }
     onMoved: { if(pressed) pendingPosition=value; else playback.seek(value) }
     onPressedChanged: { if(pressed) pendingPosition=value; else if(enabled) playback.seek(pendingPosition) }
     ToolTip.visible: hovered || pressed
     ToolTip.text: pressed ? win.timeLabel(pendingPosition) : "Rotellina o frecce: 1 secondo"
     background: Rectangle { x: 0; y: (timeline.height-height)/2; width: timeline.width; height: 4; radius: 2; color: win.rail; Rectangle { height: parent.height; radius: parent.radius; color: win.silver; width: timeline.visualPosition*parent.width } }
     handle: Rectangle { x: timeline.visualPosition*(timeline.width-width); y: (timeline.height-height)/2; width: 13; height: 13; radius: 7; color: win.silver }
    }
   }
   Row { id: controls; anchors.right: audioControls.left; anchors.rightMargin: 14; y: transport.narrow ? 43 : (parent.height-height)/2; height: 52; spacing: transport.narrow ? 8 : Math.max(8,Math.min(32,(transport.width-840)*0.043));
    Rectangle { width: 1; height: 30; color: win.line; anchors.verticalCenter: parent.verticalCenter }
    IconButton { kind: "prev"; caption: "Video precedente"; onClicked: playback.previous(); enabled: playback.currentIndex>0; anchors.verticalCenter: parent.verticalCenter }
    Column { anchors.verticalCenter: parent.verticalCenter; spacing: 0
     IconButton { kind: "back"; height: 34; caption: "Indietro 10 secondi"; enabled: playback.duration>0; onClicked: playback.seek(Math.max(0,playback.position-10)) }
     Text { anchors.horizontalCenter: parent.horizontalCenter; text: "−10 s"; font.pixelSize: 11; color: win.ink }
    }
    IconButton { kind: playback.playing ? "pause" : "play"; caption: playback.playing?"Pausa":"Riproduci"; onClicked: playback.togglePlayback(); enabled: playback.currentIndex>=0; round: true; accent: true; width: 50; height: width; anchors.verticalCenter: parent.verticalCenter }
    Column { anchors.verticalCenter: parent.verticalCenter; spacing: 0
     IconButton { kind: "forward"; height: 34; caption: "Avanti 10 secondi"; enabled: playback.duration>0; onClicked: playback.seek(Math.min(playback.duration,playback.position+10)) }
     Text { anchors.horizontalCenter: parent.horizontalCenter; text: "+10 s"; font.pixelSize: 11; color: win.ink }
    }
    IconButton { kind: "next"; caption: "Video successivo"; onClicked: playback.next(); enabled: playback.currentIndex+1<playback.files.length; anchors.verticalCenter: parent.verticalCenter }
   }
   Row { id: audioControls; anchors.right: parent.right; anchors.rightMargin: 14; y: transport.narrow ? 49 : (parent.height-height)/2; height: 40; spacing: 8
    Rectangle { width: 1; height: 30; color: win.line; anchors.verticalCenter: parent.verticalCenter }
    IconButton { kind: "volume"; width: 34; height: 40; caption: "Volume"; onClicked: { if(volumeSlider.value>0){volumeSlider.previous=volumeSlider.value;volumeSlider.value=0}else volumeSlider.value=volumeSlider.previous;playback.volume(volumeSlider.value) } }
    Slider { id: volumeSlider; property real previous: 100; width: transport.width>=1000?110:74; height: 40; from: 0; to: 150; value: 100; onMoved: playback.volume(value)
     ToolTip.visible: hovered || pressed; ToolTip.text: Math.round(value)+"%" + (value>100?" · amplificazione":"")
     background: Rectangle { x: volumeSlider.leftPadding; y: (volumeSlider.height-height)/2; width: volumeSlider.availableWidth; height: 4; radius: 2; color: win.rail; Rectangle { width: volumeSlider.visualPosition*parent.width; height: parent.height; radius: 2; color: win.silver } }
     handle: Rectangle { x: volumeSlider.leftPadding+volumeSlider.visualPosition*(volumeSlider.availableWidth-width); y: (volumeSlider.height-height)/2; width: 13; height: 13; radius: 7; color: win.silver }
    }
    Rectangle { width: 1; height: 30; color: win.line; anchors.verticalCenter: parent.verticalCenter }
    IconButton { kind: "full"; caption: win.fullMode?"Esci da schermo intero":"Schermo intero"; onClicked: win.toggleFull() }
   }
  }
 }
 Rectangle {
  id: playlist; visible: win.playlistVisible && !win.fullMode; anchors.right: parent.right; anchors.rightMargin: 0; anchors.top: player.top; anchors.bottom: player.bottom; width: Math.min(320, win.width * 0.25); radius: 0; color: win.bg; border.color: win.line
  Text { x: 20; y: 18; text: "Playlist"; color: win.ink; font.pixelSize: 18; font.weight: Font.DemiBold }
  Rectangle { x: 16; y: 55; width: parent.width-32; height: 1; color: win.line }
  Text { x: 20; y: 76; text: playback.files.length ? playback.files.length+" video" : "Nessuna cartella selezionata"; color: win.muted; font.pixelSize: 12 }
  ListView { visible: win.demoMode; anchors.top: parent.top; anchors.topMargin: 108; anchors.bottom: parent.bottom; anchors.bottomMargin: 12; anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 12; spacing: 6; clip: true
   model: [{name:"Paesaggio 01.mp4",duration:"04:32",tone:"#55434D"},{name:"Paesaggio 02.mkv",duration:"08:15",tone:"#38474D"},{name:"Paesaggio 03.mp4",duration:"03:48",tone:"#635044"},{name:"Paesaggio 04.mov",duration:"12:06",tone:"#444255"},{name:"Paesaggio 05.mp4",duration:"06:21",tone:"#4B5148"}]
   delegate: Rectangle { required property var modelData; required property int index; width: ListView.view.width; height: 62; radius: 8; color: win.selectedDemo===index ? win.activeFill : win.panel; border.color: win.selectedDemo===index ? win.silver : win.line
    Rectangle { id: thumb; x: 8; y: 8; width: Math.min(88,parent.width*0.36); height: 46; radius: 5; color: modelData.tone; Text { anchors.centerIn: parent; text: "▶"; color: win.ink; font.pixelSize: 18 } }
    Text { x: thumb.x+thumb.width+8; y: 12; width: parent.width-x-8; elide: Text.ElideRight; text: modelData.name; color: win.ink; font.pixelSize: 12 }
    Text { x: thumb.x+thumb.width+8; y: 33; text: modelData.duration; color: win.muted; font.pixelSize: 11 }
    TapHandler { onTapped: win.selectedDemo=index }
   }
  }
  ListView { visible: playback.files.length>0; anchors.fill: parent; anchors.topMargin: 108; anchors.leftMargin: 12; anchors.rightMargin: 12; anchors.bottomMargin: 12; clip: true; spacing: 6; model: playback.files
 delegate: Rectangle { required property string modelData; required property int index; width: ListView.view.width; height: 62; radius: 8; color: playback.currentIndex===index ? win.activeFill : win.panel; border.color: playback.currentIndex===index ? win.silver : win.line; id: realRow
 property string previewUrl: ""
 property string durationText: "—"
 function refreshPreview(){previewUrl=playback.thumbnail(index);durationText=playback.lengthLabel(index)}
 Component.onCompleted: { playback.requestPreview(index); refreshPreview() }
 onModelDataChanged: { playback.requestPreview(index); refreshPreview() }
 Connections { target: playback; function onPreviewChanged(){realRow.refreshPreview()} }
 Rectangle { id: realThumb; x: 8; y: 8; width: Math.min(88,parent.width*0.36); height: 46; radius: 5; color: win.line; clip: true
 Text { anchors.centerIn: parent; text: "▶"; color: win.muted; visible: realImage.status!==Image.Ready }
 Image { id: realImage; anchors.fill: parent; source: realRow.previewUrl; asynchronous: true; fillMode: Image.PreserveAspectFit }
 }
 Text { x: realThumb.x+realThumb.width+8; y: 12; width: parent.width-x-8; elide: Text.ElideRight; text: modelData; color: win.ink; font.pixelSize: 12 }
 Text { x: realThumb.x+realThumb.width+8; y: 33; text: realRow.durationText; color: win.muted; font.pixelSize: 11 }
 TapHandler { onTapped: playback.select(index) } }
 }
 Column { visible: !win.demoMode && playback.files.length===0; anchors.centerIn: parent; spacing: 12; IconButton { kind: "list"; anchors.horizontalCenter: parent.horizontalCenter; enabled: false } Text { text: "Apri una cartella di video"; color: win.muted; font.pixelSize: 14 } }
 }
}

