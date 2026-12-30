include_guard(GLOBAL)

# Read a property into out, with the arguments of get_property(). That command unsets the variable
# if there is no such property, and then a cache variable of the same name takes its place.
macro(_targets_property out)
  get_property(_targets_value ${ARGN})
  set(${out} "${_targets_value}")
endmacro()
