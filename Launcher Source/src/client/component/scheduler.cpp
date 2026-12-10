#include <std_include.hpp>
#include "loader/component_loader.hpp"
#include "game/game.hpp"

#include "scheduler.hpp"

#include <utils/concurrency.hpp>
#include <utils/hook.hpp>
#include <utils/thread.hpp>

// 3TB intro diagnostic: draw into the game's own D3D11 back buffer.
#include <dxgi.h>
#include <d3d11.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <atomic>
#include <filesystem>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <cwchar>
#include <vector>
#include <mutex>
#pragma comment(lib, "windowscodecs.lib")
#pragma comment(lib, "ole32.lib")

namespace intro3tb
{
    using Microsoft::WRL::ComPtr;
    using FactoryFn = HRESULT (WINAPI*)(REFIID, void**);
    using SwapFn = HRESULT (STDMETHODCALLTYPE*)(IDXGIFactory*, IUnknown*, DXGI_SWAP_CHAIN_DESC*, IDXGISwapChain**);
    using PresentFn = HRESULT (STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT);
    std::atomic<SwapFn> real_swap{nullptr};
    std::atomic<PresentFn> real_present{nullptr};
    std::atomic<IDXGISwapChain*> selected{nullptr};
    std::mutex hook_lock, draw_lock;
    bool finished = false;
    constexpr unsigned int total_units = 150000u;
    constexpr ULONGLONG safety_timeout_ms = 8000;
    constexpr unsigned int loop_start = 48u;
    constexpr unsigned int loop_count = 72u;
    ULONGLONG started = 0;
    ULONGLONG last_success = 0;
    // 1000 units per video frame, 30 units per millisecond.
    // Advance on successful Presents. Once the title is revealed, loop the animated tail.
    unsigned int active_units = 0;
    int last_frame = -1;
    int last_logged_frame = -1;
    UINT width = 0, height = 0;
    DXGI_FORMAT format = DXGI_FORMAT_UNKNOWN;
    ComPtr<ID3D11Texture2D> image;

    std::filesystem::path directory()
    {
        wchar_t buf[32768]{};
        const DWORD n = GetModuleFileNameW(nullptr, buf, 32768);
        if (!n || n >= 32768) throw std::runtime_error("launcher path unavailable");
        return std::filesystem::path(buf).parent_path();
    }
    void log(const char* msg) noexcept
    {
        try {
            FILE* f = nullptr;
            if (_wfopen_s(&f, (directory()/L"intro_dx11.log").c_str(), L"a") == 0 && f) {
                std::fprintf(f, "%llu %s\n", static_cast<unsigned long long>(GetTickCount64()), msg);
                std::fclose(f);
            }
        } catch (...) {}
    }
    void check(HRESULT hr, const char* msg)
    {
        if (FAILED(hr)) {
            char buf[200]{};
            std::snprintf(buf, sizeof(buf), "%s: HRESULT 0x%08lX", msg, static_cast<unsigned long>(hr));
            throw std::runtime_error(buf);
        }
    }
    // Patch one COM vtable slot. If another implementation appears, leave it alone.
    template<class Fn> bool hook_slot(void* obj, size_t index, Fn hook, std::atomic<Fn>& original)
    {
        if (!obj) return false;
        std::lock_guard<std::mutex> guard(hook_lock);
        auto** table = *reinterpret_cast<void***>(obj);
        auto** slot = table + index;
        const auto prev = reinterpret_cast<Fn>(*slot);
        if (prev == hook) return original.load() != nullptr;
        if (original.load() && original.load() != prev) return false;
        DWORD protection = 0;
        if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &protection)) return false;
        original.store(prev);
        InterlockedExchangePointer(reinterpret_cast<PVOID volatile*>(slot), reinterpret_cast<void*>(hook));
        DWORD ignored = 0;
        VirtualProtect(slot, sizeof(void*), protection, &ignored);
        return true;
    }
    struct com_scope
    {
        HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        ~com_scope() { if (SUCCEEDED(hr)) CoUninitialize(); }
    };
    // Decode JPEG to the actual back-buffer size, preserving 16:9 with black side bars.
    std::vector<unsigned char> pixels(int frame, UINT w, UINT h, bool bgra)
    {
        com_scope com;
        if (FAILED(com.hr) && com.hr != RPC_E_CHANGED_MODE) check(com.hr, "CoInitializeEx");
        ComPtr<IWICImagingFactory> factory;
        check(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
            IID_PPV_ARGS(factory.GetAddressOf())), "WIC factory");
        wchar_t name[64]{};
        swprintf_s(name, L"frame_%03d.jpg", frame + 1);
        auto file = directory()/L"frames"/name;
        ComPtr<IWICBitmapDecoder> decoder;
        check(factory->CreateDecoderFromFilename(file.c_str(), nullptr, GENERIC_READ,
            WICDecodeMetadataCacheOnDemand, decoder.GetAddressOf()), "JPEG decoder");
        ComPtr<IWICBitmapFrameDecode> source;
        check(decoder->GetFrame(0, source.GetAddressOf()), "JPEG frame");
        UINT sw=0, sh=0;
        check(source->GetSize(&sw, &sh), "JPEG size");
        if (!sw || !sh) throw std::runtime_error("empty frame");
        UINT dw=w, intro_height=h;
        if (static_cast<unsigned long long>(w)*sh > static_cast<unsigned long long>(h)*sw)
            dw = static_cast<UINT>(static_cast<unsigned long long>(h)*sw/sh);
        else intro_height = static_cast<UINT>(static_cast<unsigned long long>(w)*sh/sw);
        if (!dw || !intro_height) throw std::runtime_error("invalid scaled size");
        ComPtr<IWICBitmapScaler> scaler;
        check(factory->CreateBitmapScaler(scaler.GetAddressOf()), "WIC scaler");
        check(scaler->Initialize(source.Get(), dw, intro_height, WICBitmapInterpolationModeHighQualityCubic), "WIC scale");
        ComPtr<IWICFormatConverter> converter;
        check(factory->CreateFormatConverter(converter.GetAddressOf()), "WIC converter");
        check(converter->Initialize(scaler.Get(), bgra ? GUID_WICPixelFormat32bppBGRA : GUID_WICPixelFormat32bppRGBA,
            WICBitmapDitherTypeNone, nullptr, 0.0, WICBitmapPaletteTypeCustom), "WIC conversion");
        std::vector<unsigned char> frame_pixels(static_cast<size_t>(dw)*intro_height*4);
        check(converter->CopyPixels(nullptr, dw*4, static_cast<UINT>(frame_pixels.size()), frame_pixels.data()), "WIC pixels");
        if (dw==w && intro_height==h) return frame_pixels;
        std::vector<unsigned char> out(static_cast<size_t>(w)*h*4, 0);
        for (size_t i=3; i<out.size(); i+=4) out[i]=255;
        const UINT left=(w-dw)/2, top=(h-intro_height)/2;
        for (UINT y=0; y<intro_height; ++y)
            std::memcpy(out.data()+(static_cast<size_t>(top+y)*w+left)*4, frame_pixels.data()+static_cast<size_t>(y)*dw*4, static_cast<size_t>(dw)*4);
        return out;
    }
    bool draw(IDXGISwapChain* sc)
    {
        std::lock_guard<std::mutex> guard(draw_lock);
        if (finished || selected.load()!=sc) return false;
        DXGI_SWAP_CHAIN_DESC sd{};
        check(sc->GetDesc(&sd), "swap desc");
        if (!sd.OutputWindow || !IsWindowVisible(sd.OutputWindow) || IsIconic(sd.OutputWindow)) {
            last_success=0;
            return false;
        }
        if (active_units>=total_units ||
            (started && GetTickCount64()-started>=safety_timeout_ms)) {
            finished=true; image.Reset();
            log(active_units>=total_units ? "DONE: 5 second intro complete; normal rendering restored" : "DONE: safety timeout; normal rendering restored");
            return false;
        }
        ComPtr<ID3D11Texture2D> back;
        check(sc->GetBuffer(0, IID_PPV_ARGS(back.GetAddressOf())), "back buffer");
        D3D11_TEXTURE2D_DESC d{};
        back->GetDesc(&d);
        const bool bgra = d.Format==DXGI_FORMAT_B8G8R8A8_UNORM || d.Format==DXGI_FORMAT_B8G8R8A8_UNORM_SRGB || d.Format==DXGI_FORMAT_B8G8R8X8_UNORM || d.Format==DXGI_FORMAT_B8G8R8X8_UNORM_SRGB;
        const bool rgba = d.Format==DXGI_FORMAT_R8G8B8A8_UNORM || d.Format==DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        if ((!bgra && !rgba) || d.SampleDesc.Count!=1 || d.ArraySize!=1 || d.MipLevels!=1 || !d.Width || !d.Height || d.Width>8192 || d.Height>8192)
            throw std::runtime_error("unsupported swap chain buffer; intro skipped");
        ComPtr<ID3D11Device> device;
        back->GetDevice(device.GetAddressOf());
        ComPtr<ID3D11DeviceContext> ctx;
        device->GetImmediateContext(ctx.GetAddressOf());
        if (!ctx) throw std::runtime_error("no immediate context");
        const unsigned int n=active_units/1000u;
        const int frame=static_cast<int>(n<loop_start ? n : loop_start+(n-loop_start)%loop_count);
        if (!image || width!=d.Width || height!=d.Height || format!=d.Format || last_frame!=frame) {
            auto data=pixels(frame,d.Width,d.Height,bgra);
            if (!image || width!=d.Width || height!=d.Height || format!=d.Format) {
                image.Reset();
                D3D11_TEXTURE2D_DESC td=d;
                td.Usage=D3D11_USAGE_DEFAULT; td.BindFlags=0; td.CPUAccessFlags=0; td.MiscFlags=0;
                D3D11_SUBRESOURCE_DATA init{}; init.pSysMem=data.data(); init.SysMemPitch=d.Width*4;
                check(device->CreateTexture2D(&td,&init,image.GetAddressOf()), "intro texture");
                width=d.Width; height=d.Height; format=d.Format;
            } else ctx->UpdateSubresource(image.Get(),0,nullptr,data.data(),d.Width*4,0);
            last_frame=frame;
        }
        // No graphics pipeline state changes; only copy pixels to the current back buffer.
        ctx->CopyResource(back.Get(),image.Get());
        if (!started) { started=GetTickCount64(); log("START: first intro frame copied into game back buffer"); }
        return true;
    }
    HRESULT STDMETHODCALLTYPE present(IDXGISwapChain* sc, UINT interval, UINT flags)
    {
        bool copied=false;
        const bool target=!(flags & DXGI_PRESENT_TEST) && selected.load()==sc;
        if (target) {
            try { copied=draw(sc); }
            catch (const std::exception& e) { std::lock_guard<std::mutex> lock(draw_lock); finished=true; image.Reset(); log(e.what()); }
            catch (...) { std::lock_guard<std::mutex> lock(draw_lock); finished=true; image.Reset(); log("intro skipped: unknown error"); }
        }
        const HRESULT hr=real_present.load()(sc,interval,flags);
        if (target) {
            std::lock_guard<std::mutex> lock(draw_lock);
            if (!finished && selected.load()==sc) {
                if (copied && hr==S_OK) {
                    const ULONGLONG tick=GetTickCount64();
                    if (last_frame!=last_logged_frame) {
                        if (last_frame==0 || last_frame==30 || last_frame==60 || last_frame==90 || last_frame==119) {
                            char msg[96]{};
                            std::snprintf(msg,sizeof(msg),"DISPLAY: frame %d/120",last_frame+1);
                            log(msg);
                        }
                        last_logged_frame=last_frame;
                    }
                    if (last_success) {
                        const ULONGLONG delta=tick-last_success;
                        if (delta>250) log("PAUSE: long Present gap; animation clock held");
                        else active_units+=static_cast<unsigned int>(delta>33 ? 33 : delta)*30u;
                    }
                    last_success=tick;
                } else last_success=0;
            }
        }
        return hr;
    }
    HRESULT STDMETHODCALLTYPE create_swap(IDXGIFactory* factory,IUnknown* device,DXGI_SWAP_CHAIN_DESC* desc,IDXGISwapChain** out)
    {
        HRESULT hr=real_swap.load()(factory,device,desc,out);
        if (SUCCEEDED(hr) && out && *out && desc && desc->OutputWindow) {
            try {
                if (hook_slot(*out,8,&present,real_present)) {
                    std::lock_guard<std::mutex> lock(draw_lock);
                    if (!started && !finished) selected.store(*out);
                    log("Present hook installed");
                } else log("Present hook unavailable; game untouched");
            } catch (...) { log("Present hook setup failed"); }
        }
        return hr;
    }
    HRESULT WINAPI create_factory(REFIID riid,void** out)
    {
        static HMODULE dxgi=LoadLibraryExW(L"dxgi.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32);
        static auto real=dxgi ? reinterpret_cast<FactoryFn>(GetProcAddress(dxgi,"CreateDXGIFactory")) : nullptr;
        if (!real) return E_FAIL;
        const HRESULT hr=real(riid,out);
        if (SUCCEEDED(hr) && out && *out) {
            try {
                ComPtr<IDXGIFactory> factory;
                if (SUCCEEDED(reinterpret_cast<IUnknown*>(*out)->QueryInterface(IID_PPV_ARGS(factory.GetAddressOf()))) && hook_slot(factory.Get(),10,&create_swap,real_swap))
                    log("Factory CreateSwapChain hook installed");
                else log("Factory hook unavailable; game untouched");
            } catch (...) { log("Factory hook setup failed"); }
        }
        return hr;
    }
}

namespace scheduler
{
	namespace
	{
		struct task
		{
			std::function<bool()> handler{};
			std::chrono::milliseconds interval{};
			std::chrono::high_resolution_clock::time_point last_call{};
		};

		using task_list = std::vector<task>;

		class task_pipeline
		{
		public:
			void add(task&& task)
			{
				new_callbacks_.access([&task](task_list& tasks)
				{
					tasks.emplace_back(std::move(task));
				});
			}

			void execute()
			{
				callbacks_.access([&](task_list& tasks)
				{
					this->merge_callbacks();

					for (auto i = tasks.begin(); i != tasks.end();)
					{
						const auto now = std::chrono::high_resolution_clock::now();
						const auto diff = now - i->last_call;

						if (diff < i->interval)
						{
							++i;
							continue;
						}

						i->last_call = now;

						const auto res = i->handler();
						if (res == cond_end)
						{
							i = tasks.erase(i);
						}
						else
						{
							++i;
						}
					}
				});
			}

		private:
			utils::concurrency::container<task_list> new_callbacks_;
			utils::concurrency::container<task_list, std::recursive_mutex> callbacks_;

			void merge_callbacks()
			{
				callbacks_.access([&](task_list& tasks)
				{
					new_callbacks_.access([&](task_list& new_tasks)
					{
						tasks.insert(tasks.end(), std::move_iterator<task_list::iterator>(new_tasks.begin()), std::move_iterator<task_list::iterator>(new_tasks.end()));
						new_tasks = {};
					});
				});
			}
		};

		volatile bool kill = false;
		std::thread thread;
		task_pipeline pipelines[pipeline::count];
		utils::hook::detour r_end_frame_hook;

		void execute(const pipeline type)
		{
			assert(type >= 0 && type < pipeline::count);
			pipelines[type].execute();
		}

		void r_end_frame_stub()
		{
			execute(pipeline::renderer);
			r_end_frame_hook.invoke<void>();
		}

		void server_frame_stub()
		{
			game::G_Glass_Update();
			execute(pipeline::server);
		}

		void main_frame_stub()
		{
			execute(pipeline::main);
			game::Com_Frame_Try_Block_Function();
		}
	}

	void schedule(const std::function<bool()>& callback, const pipeline type,
		const std::chrono::milliseconds delay)
	{
		assert(type >= 0 && type < pipeline::count);

		task task;
		task.handler = callback;
		task.interval = delay;
		task.last_call = std::chrono::high_resolution_clock::now();

		pipelines[type].add(std::move(task));
	}

	void loop(const std::function<void()>& callback, const pipeline type,
	          const std::chrono::milliseconds delay)
	{
		schedule([callback]()
		{
			callback();
			return cond_continue;
		}, type, delay);
	}

	void once(const std::function<void()>& callback, const pipeline type,
	          const std::chrono::milliseconds delay)
	{
		schedule([callback]()
		{
			callback();
			return cond_end;
		}, type, delay);
	}

	void on_game_initialized(const std::function<void()>& callback, const pipeline type,
	                         const std::chrono::milliseconds delay)
	{
		schedule([=]()
		{
			const auto dw_init = game::environment::is_sp() || game::Live_SyncOnlineDataFlags(0) == 0;
			if (dw_init && game::Sys_IsDatabaseReady2())
			{
				once(callback, type, delay);
				return cond_end;
			}

			return cond_continue;
		}, pipeline::main);
	}

	class component final : public component_interface
	{
	public:
		void post_start() override
		{
			thread = utils::thread::create_named_thread("Async Scheduler", []()
			{
				while (!kill)
				{
					execute(pipeline::async);
					std::this_thread::sleep_for(10ms);
				}
			});
		}

		        void* load_import(const std::string& library, const std::string& function) override
        {
            if (game::environment::is_sp() &&
                _stricmp(library.c_str(), "dxgi.dll") == 0 && function == "CreateDXGIFactory")
                return reinterpret_cast<void*>(&intro3tb::create_factory);
            return nullptr;
        }

		void post_unpack() override
		{
			r_end_frame_hook.create(SELECT_VALUE(0x140534860, 0x140601AA0), scheduler::r_end_frame_stub);

			utils::hook::call(SELECT_VALUE(0x1403BC922, 0x140413142), scheduler::main_frame_stub);
			utils::hook::call(SELECT_VALUE(0x1403185FD, 0x1403A0AF9), scheduler::server_frame_stub);
		}

		void pre_destroy() override
		{
			kill = true;
			if (thread.joinable())
			{
				thread.join();
			}
		}
	};
}

REGISTER_COMPONENT(scheduler::component)
