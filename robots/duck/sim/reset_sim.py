"""Reset the simulator to the dock with a fresh mapd (the host's reset, outpost_host.reset), as duck-eval does before each goal."""
import outpost_host

outpost_host.reset(outpost_host.load(), "apartment_backlash")
print("RESET OK")
