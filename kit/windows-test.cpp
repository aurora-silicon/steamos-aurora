// A Windows program for kit/windows: Direct3D 12 and Direct3D 11, and what x86
// code expects of its processor. It checks each result by itself, needs no
// other file, and has no sound.
//
// usage: windows-test d3d12|d3d11|cpu [--to FILE] [--frames N] [--software] [--wrong]
//   --to        write there: Proton does not pass on what a program prints
//   --software  a GPU that is only software is good enough (for CI)
//   --wrong     the GPU is asked for something else than what must come out: do
//               the checks notice?
//
// Prints "ok ...", "FAIL ..." and "note ..." lines. Exit status 0 only without
// a FAIL, and never later than a minute after the start.
#define WIN32_LEAN_AND_MEAN
#define WIDL_EXPLICIT_AGGREGATE_RETURNS
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <d3dcompiler.h>
#include <dxgi1_6.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *part = "";
static int failures, frames = 600;
static bool software, wrong_work;

static void say(const char *word, const char *format, ...) {
  va_list arguments;
  va_start(arguments, format);
  printf("%s %s, %d bit: ", word, part, (int)sizeof(void *) * 8);
  vprintf(format, arguments);
  printf("\n");
  fflush(stdout);
  va_end(arguments);
  if (!strcmp(word, "FAIL")) failures++;
}

// Ends the part it is in: nothing after a call that failed means anything.
#define TRY(call) \
  do { \
    HRESULT result_ = (call); \
    if (FAILED(result_)) { say("FAIL", "%08lx from %s", (unsigned long)result_, #call); return; } \
  } while (0)
#define CHECK(condition, ...) \
  do { \
    if (!(condition)) { say("FAIL", __VA_ARGS__); return; } \
  } while (0)

// The same shaders for both: a rectangle of one colour, and squares of numbers.
// (Wine's compiler cannot write to a structured buffer.)
static const char shaders[] =
  "cbuffer Constants : register(b0) { float4 place; float4 colour; uint4 numbers; };\n"
  "float4 vs(uint id : SV_VertexID) : SV_Position { return float4(place.xy + float2(id & 1, id >> 1) * place.zw, 0, 1); }\n"
  "float4 ps() : SV_Target { return colour; }\n"
  "RWBuffer<uint> squares : register(u0);\n"
  "[numthreads(64, 1, 1)] void cs(uint3 id : SV_DispatchThreadID) { squares[id.x] = id.x * id.x + numbers.x; }\n";
struct Constants { float place[4], colour[4]; uint32_t numbers[4]; };
static const int size = 64, count = 1024, draws = 1000;
static const uint32_t seed = 1224, blue = 0xffff0000, orange = 0xff6633ff;
// The left half, in 255, 51, 102; a target is cleared to blue before.
static Constants half = {{-1, -1, 1, 2}, {1, 0.2f, 0.4f, 1}, {seed}};
static const float clear[4] = {0, 0, 1, 1};

static ID3DBlob *compile(const char *entry, const char *target) {
  ID3DBlob *code = nullptr, *errors = nullptr;
  HRESULT result = D3DCompile(shaders, sizeof shaders - 1, "shaders", nullptr, nullptr, entry, target, 0, 0, &code, &errors);
  if (FAILED(result)) say("FAIL", "%08lx from the compiler for %s: %s", (unsigned long)result, entry, errors ? (char *)errors->GetBufferPointer() : "");
  return code;
}

// Each frame's rectangles, so that a frame costs the processor something too.
static Constants moving(int frame, int draw) {
  float x = (draw % 40) / 20.f - 1, y = (draw / 40) / 12.5f - 1, shade = ((draw + frame) % 40) / 40.f;
  return {{x, y, 0.04f, 0.07f}, {shade, 1 - shade, 0.5f, 1}, {}};
}

static bool right_picture(const uint8_t *pixels, unsigned pitch) {
  int wrong = 0;
  uint32_t first = 0;
  for (int y = 0; y < size; y++)
    for (int x = 0; x < size; x++) {
      uint32_t pixel;
      memcpy(&pixel, pixels + y * pitch + x * 4, 4);
      if (pixel != (x < size / 2 ? orange : blue) && !wrong++) first = pixel;
    }
  if (wrong) say("FAIL", "%d of %d pixels are wrong, the first is %08x", wrong, size * size, first);
  else say("ok", "the picture is right");
  return !wrong;
}
static bool right_numbers(const uint32_t *numbers) {
  int wrong = 0;
  for (uint32_t i = 0; i < count; i++) wrong += numbers[i] != i * i + seed;
  if (wrong) say("FAIL", "%d of %d computed numbers are wrong", wrong, count);
  else say("ok", "the computed numbers are right");
  return !wrong;
}

static IDXGIAdapter1 *gpu(IDXGIFactory2 *factory) {
  IDXGIAdapter1 *adapter;
  if (FAILED(factory->EnumAdapters1(0, &adapter))) { say("FAIL", "there is no GPU"); return nullptr; }
  DXGI_ADAPTER_DESC1 about = {};
  adapter->GetDesc1(&about);
  say("note", "the GPU is %ls", about.Description);
  bool slow = (about.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) || wcsstr(about.Description, L"llvmpipe");
  if (slow && !software) { say("FAIL", "that GPU is only software"); return nullptr; }
  return adapter;
}

static HWND window() {
  WNDCLASSW kind = {};
  kind.lpfnWndProc = DefWindowProcW;
  kind.lpszClassName = L"windows-test";
  kind.hInstance = GetModuleHandleW(nullptr);
  RegisterClassW(&kind);
  HWND handle = CreateWindowW(kind.lpszClassName, L"windows-test", WS_POPUP | WS_VISIBLE, 0, 0, 1280, 720, nullptr, nullptr, kind.hInstance, nullptr);
  if (!handle) say("FAIL", "there is no window, error %lu", GetLastError());
  return handle;
}
static DXGI_SWAP_CHAIN_DESC1 pictures() {
  DXGI_SWAP_CHAIN_DESC1 want = {};
  want.Width = 1280, want.Height = 720, want.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
  want.SampleDesc.Count = 1, want.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT, want.BufferCount = 2;
  want.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
  return want;
}

// How long the frames took, and their work on the processor alone.
struct Clock {
  LARGE_INTEGER rate, start, last, work;
  double longest = 0, worked = 0;
  Clock() { QueryPerformanceFrequency(&rate); QueryPerformanceCounter(&start); last = start; }
  double since(LARGE_INTEGER then, LARGE_INTEGER now) { return (now.QuadPart - then.QuadPart) * 1000.0 / rate.QuadPart; }
  void begin() {
    MSG message;
    while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE)) DispatchMessageW(&message);
    QueryPerformanceCounter(&work);
  }
  void worked_until_now() { LARGE_INTEGER now; QueryPerformanceCounter(&now); worked += since(work, now); }
  void end(int frame) {
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    if (frame > 10 && since(last, now) > longest) longest = since(last, now);
    last = now;
  }
  void tell() {
    double all = since(start, last);
    say("ok", "%d frames of %d draws in a window", frames, draws);
    say("note", "%.1f frames a second, the longest took %.1f ms, the processor's part is %.2f ms", frames * 1000 / all, longest, worked / frames);
  }
};

static D3D12_RESOURCE_BARRIER change(ID3D12Resource *resource, D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after) {
  D3D12_RESOURCE_BARRIER barrier = {};
  barrier.Transition = {resource, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, before, after};
  return barrier;
}
static HRESULT buffer(ID3D12Device *device, D3D12_HEAP_TYPE heap, UINT64 bytes, D3D12_RESOURCE_FLAGS flags, D3D12_RESOURCE_STATES state, ID3D12Resource **made) {
  D3D12_HEAP_PROPERTIES where = {};
  where.Type = heap;
  D3D12_RESOURCE_DESC what = {};
  what.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER, what.Width = bytes, what.Height = 1, what.DepthOrArraySize = 1, what.MipLevels = 1;
  what.SampleDesc.Count = 1, what.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR, what.Flags = flags;
  return device->CreateCommittedResource(&where, D3D12_HEAP_FLAG_NONE, &what, state, nullptr, IID_PPV_ARGS(made));
}

static void d3d12() {
  part = "Direct3D 12";
  IDXGIFactory4 *factory;
  TRY(CreateDXGIFactory2(0, IID_PPV_ARGS(&factory)));
  IDXGIAdapter1 *adapter = gpu(factory);
  if (!adapter) return;
  ID3D12Device *device;
  TRY(D3D12CreateDevice(adapter, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)));
  const D3D_FEATURE_LEVEL known[] = {D3D_FEATURE_LEVEL_11_0, D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_12_0, D3D_FEATURE_LEVEL_12_1, D3D_FEATURE_LEVEL_12_2};
  D3D12_FEATURE_DATA_FEATURE_LEVELS levels = {ARRAYSIZE(known), known, D3D_FEATURE_LEVEL_11_0};
  TRY(device->CheckFeatureSupport(D3D12_FEATURE_FEATURE_LEVELS, &levels, sizeof levels));
  D3D12_FEATURE_DATA_SHADER_MODEL model = {D3D_SHADER_MODEL_6_6};
  if (FAILED(device->CheckFeatureSupport(D3D12_FEATURE_SHADER_MODEL, &model, sizeof model))) model.HighestShaderModel = D3D_SHADER_MODEL_5_1;
  say("note", "feature level %x, shader model %x", levels.MaxSupportedFeatureLevel, model.HighestShaderModel);

  D3D12_COMMAND_QUEUE_DESC direct = {};
  ID3D12CommandQueue *queue;
  TRY(device->CreateCommandQueue(&direct, IID_PPV_ARGS(&queue)));
  ID3D12CommandAllocator *allocators[2];
  for (auto &allocator : allocators) TRY(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
  ID3D12GraphicsCommandList *list;
  TRY(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocators[0], nullptr, IID_PPV_ARGS(&list)));
  ID3D12Fence *fence;
  TRY(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
  HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
  UINT64 sent = 0;
  auto done = [&](UINT64 value) {
    if (fence->GetCompletedValue() < value) {
      if (FAILED(fence->SetEventOnCompletion(value, event)) || WaitForSingleObject(event, 20000) != WAIT_OBJECT_0) return false;
    }
    return SUCCEEDED(device->GetDeviceRemovedReason());
  };

  D3D12_ROOT_PARAMETER parameters[2] = {};
  parameters[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
  parameters[0].Constants.Num32BitValues = sizeof(Constants) / 4;
  D3D12_DESCRIPTOR_RANGE range = {D3D12_DESCRIPTOR_RANGE_TYPE_UAV, 1, 0, 0, 0};
  parameters[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
  parameters[1].DescriptorTable = {1, &range};
  D3D12_ROOT_SIGNATURE_DESC layout = {2, parameters, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE};
  ID3DBlob *text;
  TRY(D3D12SerializeRootSignature(&layout, D3D_ROOT_SIGNATURE_VERSION_1, &text, nullptr));
  ID3D12RootSignature *root;
  TRY(device->CreateRootSignature(0, text->GetBufferPointer(), text->GetBufferSize(), IID_PPV_ARGS(&root)));
  ID3DBlob *vs = compile("vs", "vs_5_0"), *ps = compile("ps", "ps_5_0"), *cs = compile("cs", "cs_5_0");
  if (!vs || !ps || !cs) return;
  D3D12_GRAPHICS_PIPELINE_STATE_DESC draw = {};
  draw.pRootSignature = root;
  draw.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  draw.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
  draw.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  draw.SampleMask = ~0u;
  draw.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
  draw.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  draw.RasterizerState.DepthClipEnable = TRUE;
  draw.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  draw.NumRenderTargets = 1;
  draw.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  draw.SampleDesc.Count = 1;
  ID3D12PipelineState *drawing, *computing;
  TRY(device->CreateGraphicsPipelineState(&draw, IID_PPV_ARGS(&drawing)));
  D3D12_COMPUTE_PIPELINE_STATE_DESC compute = {};
  compute.pRootSignature = root;
  compute.CS = {cs->GetBufferPointer(), cs->GetBufferSize()};
  TRY(device->CreateComputePipelineState(&compute, IID_PPV_ARGS(&computing)));

  D3D12_DESCRIPTOR_HEAP_DESC three = {D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 3, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0};
  D3D12_DESCRIPTOR_HEAP_DESC one = {D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 1, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
  ID3D12DescriptorHeap *views, *access;
  TRY(device->CreateDescriptorHeap(&three, IID_PPV_ARGS(&views)));
  TRY(device->CreateDescriptorHeap(&one, IID_PPV_ARGS(&access)));
  auto view = [&](int number) {
    D3D12_CPU_DESCRIPTOR_HANDLE handle = views->GetCPUDescriptorHandleForHeapStart();
    handle.ptr += number * device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    return handle;
  };
  auto prepare = [&](D3D12_CPU_DESCRIPTOR_HANDLE target, int width, int height) {
    D3D12_VIEWPORT viewport = {0, 0, (float)width, (float)height, 0, 1};
    D3D12_RECT all = {0, 0, width, height};
    list->SetGraphicsRootSignature(root);
    list->SetPipelineState(drawing);
    list->RSSetViewports(1, &viewport);
    list->RSSetScissorRects(1, &all);
    list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
    list->OMSetRenderTargets(1, &target, FALSE, nullptr);
    list->ClearRenderTargetView(target, clear, 0, nullptr);
  };
  auto send = [&]() {
    HRESULT closed = list->Close();
    if (FAILED(closed)) return closed;
    ID3D12CommandList *lists[] = {list};
    queue->ExecuteCommandLists(1, lists);
    return queue->Signal(fence, ++sent);
  };

  D3D12_HEAP_PROPERTIES local = {};
  local.Type = D3D12_HEAP_TYPE_DEFAULT;
  D3D12_RESOURCE_DESC square = {};
  square.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D, square.Width = size, square.Height = size, square.DepthOrArraySize = 1, square.MipLevels = 1;
  square.Format = DXGI_FORMAT_R8G8B8A8_UNORM, square.SampleDesc.Count = 1, square.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
  D3D12_CLEAR_VALUE cleared = {};
  cleared.Format = square.Format;
  memcpy(cleared.Color, clear, sizeof clear);
  ID3D12Resource *target, *numbers, *back;
  TRY(device->CreateCommittedResource(&local, D3D12_HEAP_FLAG_NONE, &square, D3D12_RESOURCE_STATE_RENDER_TARGET, &cleared, IID_PPV_ARGS(&target)));
  TRY(buffer(device, D3D12_HEAP_TYPE_DEFAULT, count * 4, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COMMON, &numbers));
  // The picture's rows of 256 bytes, as a copy needs them, then the numbers.
  const UINT64 picture = size * 256;
  TRY(buffer(device, D3D12_HEAP_TYPE_READBACK, picture + count * 4, D3D12_RESOURCE_FLAG_NONE, D3D12_RESOURCE_STATE_COPY_DEST, &back));
  device->CreateRenderTargetView(target, nullptr, view(2));
  D3D12_UNORDERED_ACCESS_VIEW_DESC typed = {};
  typed.Format = DXGI_FORMAT_R32_UINT, typed.ViewDimension = D3D12_UAV_DIMENSION_BUFFER, typed.Buffer.NumElements = count;
  device->CreateUnorderedAccessView(numbers, nullptr, &typed, access->GetCPUDescriptorHandleForHeapStart());

  prepare(view(2), size, size);
  list->SetGraphicsRoot32BitConstants(0, sizeof half / 4, &half, 0);
  list->DrawInstanced(4, 1, 0, 0);
  list->SetDescriptorHeaps(1, &access);
  list->SetComputeRootSignature(root);
  list->SetPipelineState(computing);
  list->SetComputeRoot32BitConstants(0, sizeof half / 4, &half, 0);
  D3D12_RESOURCE_BARRIER write = change(numbers, D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
  list->ResourceBarrier(1, &write);
  list->SetComputeRootDescriptorTable(1, access->GetGPUDescriptorHandleForHeapStart());
  list->Dispatch(count / 64, 1, 1);
  D3D12_RESOURCE_BARRIER read[] = {change(target, D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE),
    change(numbers, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE)};
  list->ResourceBarrier(2, read);
  D3D12_TEXTURE_COPY_LOCATION from = {}, to = {};
  from.pResource = target, from.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
  to.pResource = back, to.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
  to.PlacedFootprint.Footprint = {square.Format, size, size, 1, 256};
  list->CopyTextureRegion(&to, 0, 0, 0, &from, nullptr);
  list->CopyBufferRegion(back, picture, numbers, 0, count * 4);
  TRY(send());
  CHECK(done(sent), "the GPU did not get to its end, %08lx", (unsigned long)device->GetDeviceRemovedReason());
  uint8_t *seen;
  TRY(back->Map(0, nullptr, (void **)&seen));
  bool right = right_picture(seen, 256);
  right &= right_numbers((uint32_t *)(seen + picture));
  back->Unmap(0, nullptr);
  if (!right) return;

  HWND handle = window();
  if (!handle) return;
  DXGI_SWAP_CHAIN_DESC1 want = pictures();
  IDXGISwapChain1 *made;
  TRY(factory->CreateSwapChainForHwnd(queue, handle, &want, nullptr, nullptr, &made));
  IDXGISwapChain3 *chain;
  TRY(made->QueryInterface(IID_PPV_ARGS(&chain)));
  ID3D12Resource *screens[2];
  for (int i = 0; i < 2; i++) {
    TRY(chain->GetBuffer(i, IID_PPV_ARGS(&screens[i])));
    device->CreateRenderTargetView(screens[i], nullptr, view(i));
  }
  UINT64 used[2] = {};
  Clock clock;
  for (int frame = 0; frame < frames; frame++) {
    int now = chain->GetCurrentBackBufferIndex();
    CHECK(done(used[now]), "the GPU did not get to the end of a frame before %d, %08lx", frame, (unsigned long)device->GetDeviceRemovedReason());
    clock.begin();
    TRY(allocators[now]->Reset());
    TRY(list->Reset(allocators[now], nullptr));
    D3D12_RESOURCE_BARRIER begin = change(screens[now], D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
    list->ResourceBarrier(1, &begin);
    prepare(view(now), 1280, 720);
    for (int i = 0; i < draws; i++) {
      Constants constants = moving(frame, i);
      list->SetGraphicsRoot32BitConstants(0, sizeof constants / 4, &constants, 0);
      list->DrawInstanced(4, 1, 0, 0);
    }
    D3D12_RESOURCE_BARRIER end = change(screens[now], D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT);
    list->ResourceBarrier(1, &end);
    TRY(send());
    used[now] = sent;
    clock.worked_until_now();
    TRY(chain->Present(1, 0));
    clock.end(frame);
  }
  CHECK(done(sent), "the GPU did not get to the last frame's end, %08lx", (unsigned long)device->GetDeviceRemovedReason());
  clock.tell();
}

static void d3d11() {
  part = "Direct3D 11";
  IDXGIFactory2 *factory;
  TRY(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  IDXGIAdapter1 *adapter = gpu(factory);
  if (!adapter) return;
  const D3D_FEATURE_LEVEL known[] = {D3D_FEATURE_LEVEL_12_1, D3D_FEATURE_LEVEL_12_0, D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  D3D_FEATURE_LEVEL level;
  ID3D11Device *device;
  ID3D11DeviceContext *context;
  TRY(D3D11CreateDevice(adapter, D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, known, ARRAYSIZE(known), D3D11_SDK_VERSION, &device, &level, &context));
  say("note", "feature level %x", level);

  ID3DBlob *vs = compile("vs", "vs_5_0"), *ps = compile("ps", "ps_5_0"), *cs = compile("cs", "cs_5_0");
  if (!vs || !ps || !cs) return;
  ID3D11VertexShader *corners;
  ID3D11PixelShader *paint;
  ID3D11ComputeShader *compute;
  TRY(device->CreateVertexShader(vs->GetBufferPointer(), vs->GetBufferSize(), nullptr, &corners));
  TRY(device->CreatePixelShader(ps->GetBufferPointer(), ps->GetBufferSize(), nullptr, &paint));
  TRY(device->CreateComputeShader(cs->GetBufferPointer(), cs->GetBufferSize(), nullptr, &compute));
  D3D11_RASTERIZER_DESC both = {};
  both.FillMode = D3D11_FILL_SOLID, both.CullMode = D3D11_CULL_NONE, both.DepthClipEnable = TRUE;
  ID3D11RasterizerState *sides;
  TRY(device->CreateRasterizerState(&both, &sides));
  D3D11_BUFFER_DESC small = {sizeof(Constants), D3D11_USAGE_DYNAMIC, D3D11_BIND_CONSTANT_BUFFER, D3D11_CPU_ACCESS_WRITE, 0, 0};
  ID3D11Buffer *constants;
  TRY(device->CreateBuffer(&small, nullptr, &constants));
  auto set = [&](const Constants &values) {
    D3D11_MAPPED_SUBRESOURCE mapped;
    HRESULT result = context->Map(constants, 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped);
    if (FAILED(result)) return result;
    memcpy(mapped.pData, &values, sizeof values);
    context->Unmap(constants, 0);
    return S_OK;
  };
  auto prepare = [&](ID3D11RenderTargetView *target, int width, int height) {
    D3D11_VIEWPORT viewport = {0, 0, (float)width, (float)height, 0, 1};
    context->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
    context->VSSetShader(corners, nullptr, 0);
    context->PSSetShader(paint, nullptr, 0);
    context->VSSetConstantBuffers(0, 1, &constants);
    context->PSSetConstantBuffers(0, 1, &constants);
    context->RSSetState(sides);
    context->RSSetViewports(1, &viewport);
    context->OMSetRenderTargets(1, &target, nullptr);
    context->ClearRenderTargetView(target, clear);
  };
  // Map waits for as long as the GPU takes, so ask first.
  auto done = [&](ID3D11Resource *resource, D3D11_MAPPED_SUBRESOURCE *mapped) {
    HRESULT result = DXGI_ERROR_WAS_STILL_DRAWING;
    for (int i = 0; i < 2000 && result == DXGI_ERROR_WAS_STILL_DRAWING; i++) {
      result = context->Map(resource, 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, mapped);
      if (result == DXGI_ERROR_WAS_STILL_DRAWING) Sleep(10);
    }
    return result;
  };

  D3D11_TEXTURE2D_DESC square = {size, size, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
  ID3D11Texture2D *target, *picture;
  TRY(device->CreateTexture2D(&square, nullptr, &target));
  square.Usage = D3D11_USAGE_STAGING, square.BindFlags = 0, square.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  TRY(device->CreateTexture2D(&square, nullptr, &picture));
  ID3D11RenderTargetView *view;
  TRY(device->CreateRenderTargetView(target, nullptr, &view));
  D3D11_BUFFER_DESC many = {count * 4, D3D11_USAGE_DEFAULT, D3D11_BIND_UNORDERED_ACCESS, 0, 0, 0};
  ID3D11Buffer *numbers, *copy;
  TRY(device->CreateBuffer(&many, nullptr, &numbers));
  many.Usage = D3D11_USAGE_STAGING, many.BindFlags = 0, many.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
  TRY(device->CreateBuffer(&many, nullptr, &copy));
  D3D11_UNORDERED_ACCESS_VIEW_DESC typed = {};
  typed.Format = DXGI_FORMAT_R32_UINT, typed.ViewDimension = D3D11_UAV_DIMENSION_BUFFER, typed.Buffer.NumElements = count;
  ID3D11UnorderedAccessView *access;
  TRY(device->CreateUnorderedAccessView(numbers, &typed, &access));

  TRY(set(half));
  prepare(view, size, size);
  context->Draw(4, 0);
  context->CSSetShader(compute, nullptr, 0);
  context->CSSetConstantBuffers(0, 1, &constants);
  context->CSSetUnorderedAccessViews(0, 1, &access, nullptr);
  context->Dispatch(count / 64, 1, 1);
  context->CopyResource(picture, target);
  context->CopyResource(copy, numbers);
  context->Flush();
  D3D11_MAPPED_SUBRESOURCE mapped;
  TRY(done(picture, &mapped));
  bool right = right_picture((uint8_t *)mapped.pData, mapped.RowPitch);
  context->Unmap(picture, 0);
  TRY(done(copy, &mapped));
  right &= right_numbers((uint32_t *)mapped.pData);
  context->Unmap(copy, 0);
  if (!right) return;

  HWND handle = window();
  if (!handle) return;
  DXGI_SWAP_CHAIN_DESC1 want = pictures();
  IDXGISwapChain1 *chain;
  TRY(factory->CreateSwapChainForHwnd(device, handle, &want, nullptr, nullptr, &chain));
  ID3D11Texture2D *screen;
  TRY(chain->GetBuffer(0, IID_PPV_ARGS(&screen)));
  ID3D11RenderTargetView *shown;
  TRY(device->CreateRenderTargetView(screen, nullptr, &shown));
  Clock clock;
  for (int frame = 0; frame < frames; frame++) {
    clock.begin();
    prepare(shown, 1280, 720);
    for (int i = 0; i < draws; i++) {
      TRY(set(moving(frame, i)));
      context->Draw(4, 0);
    }
    clock.worked_until_now();
    TRY(chain->Present(1, 0));
    clock.end(frame);
  }
  TRY(device->GetDeviceRemovedReason());
  clock.tell();
}

// What x86 code may take for granted, and other processors do not give by
// themselves: whoever sees the second of two writes also sees the first. Far
// apart, so that they are not one write to the memory.
alignas(256) static volatile LONG first;
alignas(256) static volatile LONG second;
alignas(256) static volatile LONG sum;
static volatile LONG wrong_order;
static const int rounds = 20000000;
static DWORD WINAPI writer(void *) {
  for (int i = 1; i <= rounds; i++) {
    first = i;
    second = i;
  }
  return 0;
}
static DWORD WINAPI reader(void *) {
  for (LONG seen = 0; seen < rounds;) {
    seen = second;
    if (first < seen) InterlockedIncrement(&wrong_order);
  }
  return 0;
}
static DWORD WINAPI adder(void *) {
  for (int i = 0; i < 1000000; i++) InterlockedIncrement(&sum);
  return 0;
}
static bool together(int number, LPTHREAD_START_ROUTINE one, LPTHREAD_START_ROUTINE other) {
  HANDLE threads[4];
  for (int i = 0; i < number; i++)
    if (!(threads[i] = CreateThread(nullptr, 0, i ? other : one, nullptr, 0, nullptr))) return false;
  return WaitForMultipleObjects(number, threads, TRUE, 40000) == WAIT_OBJECT_0;
}
static uint64_t third() {
  volatile long double one = 1, three = 3, result = one / three;
  uint64_t mantissa;
  memcpy(&mantissa, (const void *)&result, sizeof mantissa);
  return mantissa;
}
static void cpu() {
  part = "processor";
  SYSTEM_INFO system;
  GetNativeSystemInfo(&system);
  say("note", "%lu processors, architecture %u, level %u", system.dwNumberOfProcessors, system.wProcessorArchitecture, system.wProcessorLevel);
  // The old floating point unit: Windows starts a program with 53 bits of
  // precision. One that asks for all 64 gets them only if Proton's settings for
  // FEX say so (X87ReducedPrecision, a matter of speed).
  uint64_t windows = third();
  const uint16_t full = 0x37f;
  __asm__ volatile("fldcw %0" : : "m"(full));
  uint64_t all = third();
  if (windows == 0xaaaaaaaaaaaaa800) say("ok", "a third has 53 bits");
  else say("FAIL", "a third is %016llx", (unsigned long long)windows);
  say("note", "a third with all bits is %016llx", (unsigned long long)all);
  CHECK(together(4, adder, adder), "four threads that add did not end");
  if (sum == 4000000) say("ok", "no thread lost an addition");
  else say("FAIL", "four threads added up to %ld, not 4000000", sum);
  CHECK(together(2, writer, reader), "two threads that share memory did not end");
  if (!wrong_order) say("ok", "writes are seen in their order");
  else say("FAIL", "writes were seen in the wrong order %ld times", wrong_order);
}

static DWORD WINAPI limit(void *) {
  Sleep(60000);
  say("FAIL", "it did not get to its end in a minute");
  ExitProcess(3);
}

int main(int number, char **arguments) {
  void (*test)() = nullptr;
  for (int i = 1; i < number; i++) {
    if (!strcmp(arguments[i], "d3d12")) test = d3d12;
    else if (!strcmp(arguments[i], "d3d11")) test = d3d11;
    else if (!strcmp(arguments[i], "cpu")) test = cpu;
    else if (!strcmp(arguments[i], "--software")) software = true;
    else if (!strcmp(arguments[i], "--wrong")) wrong_work = true;
    else if (!strcmp(arguments[i], "--to") && i + 1 < number) { if (!freopen(arguments[++i], "w", stdout)) return 2; }
    else if (!strcmp(arguments[i], "--frames") && i + 1 < number) frames = atoi(arguments[++i]);
    else test = nullptr, i = number;
  }
  if (!test || frames < 1) {
    printf("usage: windows-test d3d12|d3d11|cpu [--to FILE] [--frames N] [--software] [--wrong]\n");
    return 2;
  }
  if (wrong_work) half.colour[1] = 0.21f, half.numbers[0]++;
  CreateThread(nullptr, 0, limit, nullptr, 0, nullptr);
  test();
  // Without the DLLs' own ends, which could hang after everything was right.
  fflush(stdout);
  TerminateProcess(GetCurrentProcess(), failures ? 1 : 0);
}
