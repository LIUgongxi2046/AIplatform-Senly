// Execute the unchanged v4 assertions; keep the v5 verification report separate.
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const sourcePath=path.join(__dirname,'developer-v4.test.cjs');
const runner=new Module(sourcePath,module);
runner.filename=sourcePath;
runner.paths=Module._nodeModulePaths(__dirname);
runner._compile(fs.readFileSync(sourcePath,'utf8').replace('tests/developer-v4-results.json','tests/developer-v5-legacy-results.json'),sourcePath);
