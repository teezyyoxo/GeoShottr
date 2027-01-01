// The QWidget backing store is SDR. Present the photo alone on a scRGB child
// surface, leaving the window controls and desktop theme in the Qt backing store.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_6.h>
#include <wrl/client.h>
#include <algorithm>
#include <memory>

using Microsoft::WRL::ComPtr;
namespace {
constexpr auto format = DXGI_FORMAT_R16G16B16A16_FLOAT;
constexpr auto space = DXGI_COLOR_SPACE_RGB_FULL_G10_NONE_P709;

struct Surface {
    HWND window;
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<IDXGISwapChain3> chain;
    int width = 0, height = 0;

    bool create(HWND hwnd) {
        window = hwnd;
        ComPtr<IDXGIDevice> dxgi;
        ComPtr<IDXGIAdapter> adapter;
        ComPtr<IDXGIFactory2> factory;
        if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr,
                0, D3D11_SDK_VERSION, &device, nullptr, &context)) ||
            FAILED(device.As(&dxgi)) || FAILED(dxgi->GetAdapter(&adapter)) ||
            FAILED(adapter->GetParent(IID_PPV_ARGS(&factory)))) return false;

        DXGI_SWAP_CHAIN_DESC1 desc{};
        desc.Format = format;
        desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        desc.BufferCount = 2;
        desc.SampleDesc.Count = 1;
        desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
        desc.AlphaMode = DXGI_ALPHA_MODE_IGNORE;
        ComPtr<IDXGISwapChain1> swap;
        UINT support = 0;
        if (FAILED(factory->CreateSwapChainForHwnd(device.Get(), hwnd, &desc, nullptr, nullptr, &swap)) ||
            FAILED(swap.As(&chain)) || FAILED(chain->CheckColorSpaceSupport(space, &support)) ||
            !(support & DXGI_SWAP_CHAIN_COLOR_SPACE_SUPPORT_FLAG_PRESENT)) return false;
        factory->MakeWindowAssociation(hwnd, DXGI_MWA_NO_ALT_ENTER);
        return true;
    }

    bool present(const BYTE* data, int w, int h, int x, int y) {
        RECT rect{};
        if (!GetClientRect(window, &rect) || !data || w <= 0 || h <= 0) return false;
        if (rect.right == 0 || rect.bottom == 0) return true;
        if (width != rect.right || height != rect.bottom) {
            if (FAILED(chain->ResizeBuffers(0, rect.right, rect.bottom, format, 0)) ||
                FAILED(chain->SetColorSpace1(space))) return false;
            width = rect.right;
            height = rect.bottom;
        }
        ComPtr<ID3D11Texture2D> target;
        ComPtr<ID3D11RenderTargetView> view;
        if (FAILED(chain->GetBuffer(0, IID_PPV_ARGS(&target))) ||
            FAILED(device->CreateRenderTargetView(target.Get(), nullptr, &view))) return false;
        const float background[] = {0.003f, 0.004f, 0.006f, 1.f};
        context->ClearRenderTargetView(view.Get(), background);
        // Source is tightly packed RGBA16F. Upload just the visible rectangle
        // when inspecting an image larger than the physical display at 1:1.
        int left = std::max(x, 0), top = std::max(y, 0);
        int right = std::min(width, x+w), bottom = std::min(height, y+h);
        if (right <= left || bottom <= top) return false;
        D3D11_BOX box{UINT(left), UINT(top), 0, UINT(right), UINT(bottom), 1};
        const BYTE* start = data + (size_t(top-y)*w + (left-x))*8;
        context->UpdateSubresource(target.Get(), 0, &box, start, w*8, 0);
        return SUCCEEDED(chain->Present(1, 0));
    }
};
}

extern "C" __declspec(dllexport) void* gs_view_open(HWND hwnd) {
    auto view = std::unique_ptr<Surface>(new(std::nothrow) Surface);
    return view && view->create(hwnd) ? view.release() : nullptr;
}

extern "C" __declspec(dllexport) int gs_view_present(Surface* view, const BYTE* data,
                                                      int w, int h, int x, int y) {
    return view && view->present(data, w, h, x, y);
}

extern "C" __declspec(dllexport) void gs_view_close(Surface* view) {
    delete view;
}
