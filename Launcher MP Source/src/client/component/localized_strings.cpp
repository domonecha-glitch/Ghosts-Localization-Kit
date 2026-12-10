#include <std_include.hpp>
#include "loader/component_loader.hpp"
#include "localized_strings.hpp"
#include "mp_presence.hpp"
#include <utils/hook.hpp>
#include <utils/string.hpp>
#include "game/game.hpp"

namespace localized_strings
{
	namespace
	{
		utils::hook::detour seh_string_ed_get_string_hook;

		std::unordered_map<std::string, std::string>& get_localized_overrides()
		{
			static std::unordered_map<std::string, std::string> overrides;
			return overrides;
		}

		std::mutex& get_synchronization_mutex()
		{
			static std::mutex mutex;
			return mutex;
		}

		const char* seh_string_ed_get_string(const char* reference)
		{
			const auto is_multiplayer = game::environment::is_mp();
			if (is_multiplayer && reference && reference == mp_presence::template_key)
			{
				return "&&2 - &&1";
			}

			std::lock_guard<std::mutex> _(get_synchronization_mutex());
			auto& overrides = get_localized_overrides();
			const auto entry = overrides.find(reference);
			const auto* value = entry != overrides.end()
				? entry->second.c_str()
				: seh_string_ed_get_string_hook.invoke<const char*>(reference);
			if (is_multiplayer && reference && value && mp_presence::is_match_label(reference)
				&& std::strlen(value) > mp_presence::argument_bytes)
			{
				const auto short_label = mp_presence::bounded_label(value);
				return utils::string::va("%s", short_label.c_str());
			}
			return entry != overrides.end() ? utils::string::va("%s", value) : value;
		}

		unsigned int g_localized_string_index_stub(const char* name, /*ConfigString*/ unsigned int start,
		                                           unsigned int max, int create,
		                                           const char* errormsg)
		{
			create = 1;
			return game::G_FindConfigstringIndex(name, start, max, create, errormsg);
		}
	}

	void override(const std::string& key, const std::string& value)
	{
		std::lock_guard<std::mutex> _(get_synchronization_mutex());
		get_localized_overrides()[key] = value;
	}

	class component final : public component_interface
	{
	public:
		void post_unpack() override
		{
			// Change some localized strings
			seh_string_ed_get_string_hook.create(0x1404A5F60, &seh_string_ed_get_string);
		}
	};
}

REGISTER_COMPONENT(localized_strings::component)
