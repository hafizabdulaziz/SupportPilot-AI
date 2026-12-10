const fs = require('fs');
const file = 'frontend/node_modules/rollup/dist/native.js';
let content = fs.readFileSync(file, 'utf8');
const target = 'return require(id);';
const replacement = `try {
    return require(id);
} catch (err) {
    if (err.code === 'ERR_DLOPEN_FAILED') {
        console.log('[Rollup Wasm Fallback] Native binding blocked by Application Control policy. Using @rollup/wasm-node parser.');
        return require('../../@rollup/wasm-node/dist/native.js');
    }
    throw err;
}`;

if (content.includes(target)) {
    content = content.replace(target, replacement);
    fs.writeFileSync(file, content, 'utf8');
    console.log('Successfully patched rollup native.js');
} else {
    console.log('Target not found in rollup native.js');
}
