add_executable(chickstation-mini
  mini_host.cpp
)

target_link_libraries(chickstation-mini PRIVATE core util common imgui scmversion SDL3::SDL3)

add_core_resources(chickstation-mini)

if(WIN32)
  target_sources(chickstation-mini PRIVATE
    chickstation-mini.manifest
    resource.h
  )

  # We want a Windows subsystem application not console.
  set_target_properties(chickstation-mini PROPERTIES
    WIN32_EXECUTABLE TRUE
    DEBUG_POSTFIX "-debug")
endif()
