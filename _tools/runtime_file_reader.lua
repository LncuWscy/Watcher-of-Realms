-- Windows Lua stdio does not accept UTF-8 paths. Use managed Unicode file I/O.
return function(path)
  local File = CS.System.IO.File
  if not path:match('%.luac$') then return tostring(File.ReadAllText(path)) end
  -- Bytecode cannot pass through UTF-8 decoding; preserve every byte, including NUL.
  local data, chunks = File.ReadAllBytes(path), {}
  -- xLua marshals byte[] as a binary Lua string; other bindings expose arrays.
  if type(data) == 'string' then return data end
  for offset = 0, data.Length - 1, 256 do
    local values = {}
    for i = offset, math.min(offset + 255, data.Length - 1) do
      values[#values + 1] = data[i]
    end
    chunks[#chunks + 1] = string.char(table.unpack(values))
  end
  return table.concat(chunks)
end
