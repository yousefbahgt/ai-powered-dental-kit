import subprocess, textwrap
NAVY="#1F3A5F"; STEEL="#2E5C8A"; GREY="#6E7887"; LIGHT="#EEF2F7"; LINE="#9AA6B5"
HEAD=f'''
  graph [fontname="DejaVu Sans", fontsize=12, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.45, newrank=true];
  node  [fontname="DejaVu Sans", fontsize=11, shape=box, style="rounded,filled", fillcolor="white", color="{NAVY}", penwidth=1.4, margin="0.16,0.08"];
  edge  [fontname="DejaVu Sans", fontsize=9.5, color="{GREY}", arrowsize=0.75, penwidth=1.2, fontcolor="#3A4656"];
'''
def cl(name,label,body,fill=LIGHT):
    return f'subgraph cluster_{name} {{ label=<<B>{label}</B>>; labeljust=l; fontcolor="{NAVY}"; fontsize=11; style="rounded,filled"; fillcolor="{fill}"; color="#C9D1DB"; penwidth=1.0; margin=12;\n{body}\n}}\n'
def render(name, body, rankdir="TB", dpi=220):
    src=f'digraph G {{ rankdir={rankdir};{HEAD}\n{body}\n}}'
    open(name+".dot","w").write(src)
    subprocess.run(["dot","-Tpng",f"-Gdpi={dpi}",name+".dot","-o",name+".png"],check=True)
H=lambda t,s="",c="#56606E": f'<<B>{t}</B>' + (f'<BR/><FONT POINT-SIZE="9" COLOR="{c}">{s}</FONT>' if s else "") + '>'
MCU=f'shape=box, style="rounded,filled", fillcolor="{NAVY}", fontcolor="white", color="{NAVY}"'
PROC='shape=box, style="rounded,filled", fillcolor="white"'
DEC=f'shape=diamond, style="filled", fillcolor="#F4F7FB", color="{STEEL}", margin="0.05,0.03"'
TERM=f'shape=box, style="rounded,filled,bold", fillcolor="{STEEL}", fontcolor="white", color="{STEEL}"'
IO=f'shape=parallelogram, style="filled", fillcolor="#F4F7FB", color="{STEEL}"'

# ---------- 1. system architecture
render("sys", 
cl("pw","Power", f'''
 ac [label={H("AC mains")}]; psu [label={H("SMPS 12 V / 20 A")}]; fuse [label={H("Fuse")}];
 sw [label={H("Main switch")}]; es [label={H("Emergency stop")}]; bus [label={H("12 V bus")}];
 usb [label={H("USB 5 V","PC or adapter")}];
 ac->psu->fuse->sw->es->bus;''')+
cl("ui","User interfaces", f'''
 app [label={H("Android app","Bluetooth SPP")}]; pc [label={H("PC dashboard","USB serial")}];
 loc [label={H("Local controls","pedal, 2 buttons")}]; lcd [label={H("LCD 16x2","I2C")}];''')+
cl("ctl","Control", f'''
 bt [label={H("HC-05","Serial1, 9600 baud")}]; mega [label={H("Arduino Mega 2560","firmware: commands, interlocks,<BR/>timers, telemetry")}, {MCU}];
 fl [label={H("Float switches","water D7, waste D10")}];''')+
cl("act","Actuators (MOSFET-switched, 12 V)", f'''
 wp [label={H("Water pump","D5")}]; ap [label={H("Air pump","D6")}]; vp [label={H("Vacuum pump","D3")}];
 led [label={H("3 W blue LED","D9, 20 s timer")}]; mm [label={H("Micromotor","D11 PWM")}];''')+
cl("ai","Imaging and AI", f'''
 cam [label={H("Endoscope camera","5 mm, USB")}]; srv [label={H("AI service","YOLO11 caries detector")}];''')+
f'''
 app->bt [dir=both]; bt->mega [dir=both]; pc->mega [dir=both, label=" Serial0"]; loc->mega; fl->mega; mega->lcd;
 mega->wp; mega->ap; mega->vp; mega->led; mega->mm;
 bus->wp [style=dashed, color="#B0B8C4"]; usb->mega [style=dashed, color="#B0B8C4", label=" 5 V"];
 cam->pc [label=" USB"]; app->srv [dir=both, label=" HTTPS"]; pc->srv [style=dotted, dir=both, label=" browser"];
 {{rank=same; mega; bt}}
''', rankdir="LR")

# ---------- 2. power
render("power", f'''
 ac [label={H("AC mains")}]; psu [label={H("Switched-mode PSU","12 V DC, 20 A")}]; fuse [label={H("Fuse")}];
 sw [label={H("Main ON/OFF switch")}]; es [label={H("Emergency stop","cuts the 12 V line")}];
 bus [label={H("12 V distribution")}, style="rounded,filled,bold"];
 s1 [label={H("Pump switch")}]; s2 [label={H("Pump switch")}]; s3 [label={H("Pump switch")}];
 q1 [label={H("MOSFET","water")}]; q2 [label={H("MOSFET","air")}]; q3 [label={H("MOSFET","vacuum")}]; q4 [label={H("MOSFET","LED")}]; q5 [label={H("MOSFET + flyback diode","micromotor")}];
 l1 [label={H("Water pump")}]; l2 [label={H("Air pump")}]; l3 [label={H("Vacuum pump")}]; l4 [label={H("3 W blue LED")}]; l5 [label={H("Micromotor")}];
 usb [label={H("USB 5 V")}]; mega [label={H("Arduino Mega + HC-05")}, {MCU}]; gnd [label={H("Common ground","12 V GND tied to Arduino GND")}, shape=note, fillcolor="#F4F7FB"];
 ac->psu->fuse->sw->es->bus;
 bus->s1->q1->l1; bus->s2->q2->l2; bus->s3->q3->l3; bus->q4->l4; bus->q5->l5;
 usb->mega; mega->q1 [style=dashed, label=" gate signals D3, D5, D6, D9, D11"]; mega->gnd [style=dotted, arrowhead=none];
''', rankdir="LR")

# ---------- 3. fluid circuit
render("fluid",
cl("sup","Supply side (water and air)", f'''
 ct [label={H("Clean-water tank","600 ml")}]; wf [label={H("Float switch D7","LOW = tank full")}, {DEC}];
 wp [label={H("Water pump","12 V DC")}]; ap [label={H("Air pump","12 V DC, room air")}]; sy [label={H("Air / water outlet","towards the mouth")}];
 ct->wp->sy; ap->sy; wf->wp [style=dashed, color="{STEEL}", label=" enables"]; ct->wf [style=dotted, arrowhead=none];
 {{rank=same; ct; ap}}''')+
cl("suc","Suction side", f'''
 sp [label={H("Suction tip","in the mouth")}]; vp [label={H("Vacuum pump","12 V DC")}]; wt [label={H("Waste tank","600 ml")}]; xf [label={H("Float switch D10","LOW = tank full")}, {DEC}];
 sp->vp->wt; wt->xf [style=dotted, arrowhead=none]; xf->vp [style=dashed, color="#B94755", label=" blocks when full", constraint=false];''')+
''' ''', rankdir="TB")

# ---------- 4. firmware main flow
render("fw", f'''
 st [label="Power on", {TERM}];
 init [label={H("setup()","pins, pull-ups, outputs OFF,<BR/>Serial0 + Serial1 at 9600, LCD")}];
 rd [label={H("Read Serial0 and Serial1","collect characters into buffers")}];
 c1 [label="Line\\ncomplete?", {DEC}];
 pc [label={H("processCommand()","see command flowchart")}];
 bt [label={H("readLocalButtons()","suction and LED toggles")}];
 tm [label="LED on for\\n20 s?", {DEC}];
 off [label={H("LED OFF","send status")}];
 up [label={H("updateOutputs()","apply interlocks, write pins")}];
 lcd [label={H("Refresh LCD","every 500 ms")}];
 tel [label="1 s since last\\ntelemetry?", {DEC}];
 snd [label={H("Send STAT line","on both ports")}];
 st->init->rd->c1; c1->pc [label=" yes"]; c1->bt [label=" no"]; pc->bt; bt->tm; tm->off [label=" yes"]; tm->up [label=" no"]; off->up;
 up->lcd->tel; tel->snd [label=" yes"]; tel->rd [label=" no", constraint=false]; snd->rd [constraint=false, label=" loop"];
''')

# ---------- 5. command handling
render("cmd", f'''
 in [label={H("Received line")}, {IO}];
 norm [label={H("trim() and toUpperCase()")}];
 d1 [label="Output\\ncommand?", {DEC}];
 set [label={H("Update request flags","W, A, B, S, L, D:n, OFF")}];
 d2 [label="Q or H?", {DEC}];
 q [label={H("Q: refresh outputs","H: no change")}];
 ign [label={H("Unknown text","no change")}];
 up [label={H("updateOutputs()")}];
 rep [label={H("Reply STAT line","to the same port")}, {IO}];
 in->norm->d1; d1->set [label=" yes"]; d1->d2 [label=" no"]; set->up->rep; d2->q [label=" yes"]; q->rep; d2->ign [label=" no"]; ign->up;
''')

# ---------- 6. interlock logic
render("logic", f'''
 node [shape=box];
 ped [label={H("Foot pedal")}]; rw [label={H("Remote water","W1 / B1")}]; ra [label={H("Remote air","A1 / B1")}]; rs [label={H("Suction request","S1 / button")}];
 wf [label={H("Water tank full","float D7")}]; xf [label={H("Waste tank full","float D10")}];
 or1 [label="OR", shape=circle, fillcolor="#F4F7FB", width=0.5, fixedsize=true]; or2 [label="OR", shape=circle, fillcolor="#F4F7FB", width=0.5, fixedsize=true];
 and1 [label="AND", shape=circle, fillcolor="#F4F7FB", width=0.55, fixedsize=true]; and2 [label="AND", shape=circle, fillcolor="#F4F7FB", width=0.55, fixedsize=true];
 not1 [label="NOT", shape=circle, fillcolor="#F4F7FB", width=0.55, fixedsize=true];
 wp [label={H("Water pump")}, {MCU}]; ap [label={H("Air pump")}, {MCU}]; vp [label={H("Vacuum pump")}, {MCU}];
 ped->or1; rw->or1; or1->and1; wf->and1; and1->wp;
 ped->or2; ra->or2; or2->ap;
 rs->and2; xf->not1->and2; and2->vp;
''', rankdir="LR")

# ---------- 7. communication data flow
render("comm", f'''
 user [label={H("Operator")}, shape=ellipse];
 app [label={H("Android app")}]; pc [label={H("PC dashboard")}];
 hc [label={H("HC-05")}]; mega [label={H("Arduino Mega")}, {MCU}];
 user->app [label=" touch"]; user->pc [label=" click"];
 app->hc [label=" W1, S1, D:120 ...", color="{STEEL}"]; hc->mega [label=" Serial1", color="{STEEL}"];
 pc->mega [label=" Serial0 (USB)", color="{STEEL}"];
 mega->hc [label=" STAT,... every 1 s", style=dashed]; hc->app [label=" status", style=dashed]; mega->pc [label=" STAT,...", style=dashed];
 {{rank=same; app; pc}}
''', rankdir="LR")

# ---------- 8. android app flow
render("app", f'''
 st [label="App start", {TERM}];
 perm [label={H("Request Bluetooth permissions")}];
 con [label={H("CONNECT","find paired HC-05, open SPP socket")}];
 ok [label="Connected?", {DEC}];
 err [label={H("Show NOT CONNECTED","controls disabled")}];
 rx [label={H("Reader thread","read lines from socket")}];
 parse [label={H("Parse STAT line","update state")}];
 ui [label={H("Compose UI recomposes","Dashboard, Monitor")}];
 act [label={H("User action","press, release, toggle, slider")}, {IO}];
 tx [label={H("Send command","W1 / W0, S1, D:n, OFF ...")}];
 ai [label={H("AI tab","load Gradio link in WebView")}];
 st->perm->con->ok; ok->err [label=" no"]; err->con [label=" retry", constraint=false]; ok->rx [label=" yes"]; rx->parse->ui; ui->act->tx; tx->rx [style=dashed, label=" reply", constraint=false]; ui->ai [style=dotted];
''')

# ---------- 9. PC dashboard architecture
render("pcdash", 
cl("br","Browser (127.0.0.1:5000)", f'''
 pg [label={H("Dashboard pages","Overview, tanks, pumps, hand tools,<BR/>camera, alarms, history, settings")}];''')+
cl("py","Python application (local server)", f'''
 api [label={H("Web routes","commands and status")}]; ser [label={H("Serial worker","COM port, 9600 baud")}];
 par [label={H("Telemetry parser","STAT line to fields")}]; ev [label={H("Event logger","warnings, connections")}];
 cam [label={H("Camera module","USB endoscope by index")}];
 db [label={H("SQLite database","telemetry samples, events")}, shape=cylinder];''')+f'''
 mega [label={H("Arduino Mega")}, {MCU}]; endo [label={H("USB endoscope")}];
 pg->api [dir=both, label=" HTTP"]; api->ser [label=" command"]; ser->mega [dir=both, label=" USB serial"];
 ser->par; par->ev; par->db; ev->db; db->api [label=" history", constraint=false]; par->api [label=" live state", constraint=false];
 endo->cam [label=" USB video"]; cam->api [label=" frames"];
 {{rank=same; ser; cam}} {{rank=same; mega; endo}}
''', rankdir="LR")

# ---------- 10. AI training pipeline
render("aitrain", f''' st [label="Start", {TERM}]; st->ds;
 ds [label={H("Caries dataset","6,313 intraoral images<BR/>with bounding boxes")}, shape=cylinder];
 au [label={H("Audit and cleaning","file formats and labels")}];
 sp [label={H("Split","train / validation / test")}];
 tr [label={H("Train YOLO11","input 1024 px")}];
 va [label={H("Validation","mAP50 about 0.87")}];
 th [label={H("Choose thresholds","low / medium / high")}];
 ex [label={H("Export model","weights + thresholds","#D5DEEA")}, {MCU}];
 ds->au->sp->tr->va->th->ex;
''')

# ---------- 11. AI inference flow
render("aiinf", f'''
 st [label="Image received", {TERM}];
 v [label={H("Select view","frontal, buccal R/L,<BR/>occlusal upper/lower")}, {IO}];
 pre [label={H("Pre-process","RGB, resize to 1024 px")}];
 det [label={H("YOLO11 inference","boxes + confidence")}];
 d [label="Any box above\\nlow threshold?", {DEC}];
 none [label={H("Report: no suspected area")}];
 lvl [label={H("Assign level","low / medium / high")}];
 reg [label={H("Map box to region","view + box centre")}];
 ch [label={H("Update region chart","keep highest level")}];
 out [label={H("Output","annotated image, chart,<BR/>summary + disclaimer")}, {IO}];
 st->v->pre->det->d; d->none [label=" no"]; d->lvl [label=" yes"]; lvl->reg->ch->out; none->out;
''')

# ---------- 12. roadmap
render("roadmap", 
cl("h","Hardware", f'''h1 [label={H("New enclosure","lighter, organized layout")}]; h2 [label={H("Custom PCBs","drivers, power, sensors")}]; h3 [label={H("Battery power board","replaces the 12 V PSU")}]; h4 [label={H("Better sensing","level, flow, motor speed")}];''')+
cl("f","Firmware and apps", f'''f1 [label={H("Link-loss failsafe","heartbeat + auto OFF")}]; f2 [label={H("Patient sessions","records and reports")}]; f3 [label={H("Camera in the phone app")}];''')+
cl("a","AI", f'''a1 [label={H("Per-tooth FDI chart","tooth segmentation")}]; a2 [label={H("More models","gingivitis, calculus, plaque")}]; a3 [label={H("On-device inference","TFLite, offline")}]; a4 [label={H("Dental LLM assistant","reports and student Q&amp;A")}];''')+
cl("v","Validation", f'''v1 [label={H("Test-set and clinical evaluation","with supervising dentists")}];''')+
'''h1->h2->h3->h4 [style=invis]; f1->f2->f3 [style=invis]; a1->a2->a3->a4 [style=invis];''')
print("ok")

# ---------- 13. methodology
render("method",
cl("d","1. Design", f'''m1 [label={H("Requirements","users, functions, safety")}]; m2 [label={H("Architecture","blocks and interfaces")}]; m1->m2;''')+
cl("b","2. Build", f'''m3 [label={H("Hardware","power, drivers, fluids")}]; m4 [label={H("Firmware","Arduino Mega")}]; m5 [label={H("Applications","Android app, PC dashboard")}]; m6 [label={H("AI model","data, training, service")}]; m3->m4->m5->m6;''')+
cl("v","3. Verify", f'''m7 [label={H("Integration","all parts together")}]; m8 [label={H("Testing","functions, interlocks, AI")}]; m9 [label={H("Documentation","this report","#D5DEEA")}, {MCU}]; m7->m8->m9;''')+
'''m2->m3; m6->m7; {rank=same; m1; m3; m7}''')

# ---------- 14. safety layers
render("safety",
cl("h","Layer 1: Hardware", f'''s1 [label={H("Fuse","12 V supply")}]; s2 [label={H("Main switch")}]; s3 [label={H("Emergency stop","cuts the 12 V line")}]; s4 [label={H("Pump switches","isolate one pump")}]; s1->s2->s3->s4 [style=invis];''')+
cl("f","Layer 2: Firmware", f'''f1 [label={H("Water interlock","low level blocks water")}]; f2 [label={H("Suction interlock","full waste tank blocks suction")}]; f3 [label={H("Curing timer","LED off after 20 s")}]; f4 [label={H("Outputs recomputed","every loop cycle")}]; f1->f2->f3->f4 [style=invis];''')+
cl("i","Layer 3: Interfaces", f'''i1 [label={H("ALL SYSTEMS OFF","app and dashboard")}]; i2 [label={H("Controls disabled","when the link is down")}]; i3 [label={H("Real state shown","from telemetry")}]; i4 [label={H("Event log","warnings recorded")}]; i1->i2->i3->i4 [style=invis];''')+
'''{rank=same; s1; f1; i1} {rank=same; s4; f4; i4}''')

# ---------- 15. screening workflow
render("workflow",
cl("p","Preparation", f'''w1 [label={H("Power on","main switch, E-stop released")}]; w2 [label={H("Connect","app or dashboard")}]; w3 [label={H("Check tanks","clean water full, waste empty")}]; w1->w2->w3;''')+
cl("e","Examination", f'''w4 [label={H("Capture images","up to 5 standard views")}]; w5 [label={H("AI screening","upload to the service")}]; w6 [label={H("Review","boxes, levels, region chart")}]; w4->w5->w6;''')+
cl("d","Decision", f'''w7 [label={H("Clinical check","dentist confirms or rejects")}]; w8 [label={H("Plan","treat, refer or follow up")}]; w9 [label={H("Shut down","ALL OFF, empty waste tank","#D5DEEA")}, {MCU}]; w7->w8->w9;''')+
'''w3->w4; w6->w7; {rank=same; w1; w4; w7}''')
