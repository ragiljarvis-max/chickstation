add_executable(chickstation-regtest
  regtest_host.cpp
)

target_link_libraries(chickstation-regtest PRIVATE core common scmversion)

add_core_resources(chickstation-regtest)