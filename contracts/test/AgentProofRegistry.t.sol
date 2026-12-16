// SPDX-License-Identifier: Apache-2.0
pragma solidity 0.8.30;

import {AgentProofRegistry} from "../src/AgentProofRegistry.sol";

interface Vm {
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

contract AgentProofRegistryTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    AgentProofRegistry private registry;
    bytes32 constant P = keccak256("project");
    bytes32 constant A = keccak256("event A");
    bytes32 constant B = keccak256("event B");

    function setUp() public {
        registry = new AgentProofRegistry();
        registry.registerProject(P, address(this));
        registry.authorizeWriter(P, address(this));
    }

    function testWrongWriter() public {
        vm.expectRevert(AgentProofRegistry.Unauthorized.selector);
        vm.prank(address(42));
        registry.commitRoot(P, 1, A, 1, 0);
        registry.revokeWriter(P, address(this));
        vm.expectRevert(AgentProofRegistry.Unauthorized.selector);
        registry.commitRoot(P, 1, A, 1, 0);
    }

    function testImmutableChain() public {
        registry.commitRoot(P, 1, A, 1, 0);
        vm.expectRevert(AgentProofRegistry.InvalidBatch.selector);
        registry.commitRoot(P, 1, B, 1, 0);
        vm.expectRevert(AgentProofRegistry.InvalidBatch.selector);
        registry.commitRoot(P, 2, B, 1, 0);
        vm.expectRevert(AgentProofRegistry.InvalidBatch.selector);
        registry.commitRoot(P, 2, A, 1, A);
        registry.commitRoot(P, 2, B, 1, A);
        require(registry.getCommitment(P, 2).previous == A);
        require(registry.getCommitment(P, 1).root == A);
    }

    function testFuzzOrderedPair(bytes32 a, bytes32 b) public {
        bytes32 root = keccak256(abi.encodePacked(bytes1(0x01), a, b));
        registry.commitRoot(P, 1, root, 2, 0);
        bytes32[] memory path = new bytes32[](1);
        path[0] = b;
        require(registry.verifyProof(P, 1, a, 0, path));
        require(!registry.verifyProof(P, 1, a, 2, path));
        require(!registry.verifyProof(P, 1, a, 0, new bytes32[](0)));
    }

    function testDuplicateRegistration() public {
        vm.expectRevert(AgentProofRegistry.InvalidProject.selector);
        registry.registerProject(P, address(this));
    }
}

