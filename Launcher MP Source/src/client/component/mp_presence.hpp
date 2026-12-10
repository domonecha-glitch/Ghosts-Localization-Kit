#pragma once
#include <array>
#include <string>
#include <string_view>

namespace mp_presence
{
    // Keep the two substitutions plus the separator under 64 bytes with NUL.
    // The stock formatter's exact buffer size is unknown for this executable.
    inline constexpr std::size_t argument_bytes = 30;
    inline constexpr std::string_view template_key = "PRESENCE_PLAYINGMP";

    inline bool is_match_label(const std::string_view key)
    {
        if (key.starts_with("PRESENCE_MP_"))
        {
            return true;
        }

        constexpr std::array<std::string_view, 30> modes{
            "DM", "WAR", "SD", "SAB", "DOM", "KOTH", "CTF", "DD", "CONF", "TDEF",
            "SIEGE", "MTDM", "GRND", "TJUGG", "JUGG", "GUN", "INFECT", "OIC",
            "MUGGER", "ALIENS", "BLITZ", "SR", "BNTY", "GRIND", "CRANKED",
            "SOTF", "SOTF_FFA", "HORDE", "UNKNOWN_MAP", "DROPZONE",
        };
        constexpr std::string_view prefix = "PRESENCE_";
        if (!key.starts_with(prefix))
        {
            return false;
        }

        const auto suffix = key.substr(prefix.size());
        for (const auto mode : modes)
        {
            if (suffix == mode)
            {
                return true;
            }
        }
        return false;
    }

    inline std::string bounded_label(const std::string_view value)
    {
        if (value.size() <= argument_bytes)
        {
            return std::string(value);
        }

        constexpr std::string_view ellipsis = "...";
        auto begin = value.size() - (argument_bytes - ellipsis.size());
        // The presentation forms are stored in visual order. Keep the
        // right-hand part, which is the beginning when the label is read.
        while (begin < value.size() &&
               (static_cast<unsigned char>(value[begin]) & 0xC0) == 0x80)
        {
            ++begin;
        }
        const auto space = value.find(' ', begin);
        if (space != std::string_view::npos && value.size() - space >= 10)
        {
            begin = space + 1;
        }
        return std::string(ellipsis) + std::string(value.substr(begin));
    }
}
