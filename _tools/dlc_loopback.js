// Keep cached legacy endpoints on this installation's own server.
const ports = {14000:4000,14015:4015,14106:4106,19110:9110,
  24000:4000,24015:4015,24106:4106,29110:9110,
  34000:4000,34015:4015,34106:4106,39110:9110};
const installed = new Set();
Process.attachModuleObserver({onAdded(module) {
  if (module.name.toLowerCase() !== 'ws2_32.dll') return;
  for (const name of ['connect','WSAConnect']) {
    const address = module.findExportByName(name);
    if (!address || installed.has(name)) continue;
    installed.add(name);
    Interceptor.attach(address,{onEnter(args) {
      if (args[1].isNull() || args[2].toInt32()<16 || args[1].readU16()!==2) return;
      const old = (args[1].add(2).readU8()<<8)|args[1].add(3).readU8();
      const port = ports[old];
      if (!port) return;
      this.endpoint=Memory.alloc(16);Memory.copy(this.endpoint,args[1],16);
      this.endpoint.add(2).writeU8(port>>8);this.endpoint.add(3).writeU8(port&255);
      this.endpoint.add(4).writeByteArray([127,0,0,1]);args[1]=this.endpoint;
    }});
  }
}});
